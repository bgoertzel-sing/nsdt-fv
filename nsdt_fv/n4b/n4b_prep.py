#!/usr/bin/env python3
"""N4B preparation on the pod (order t-2026-12-26-nsdt-fv-n4b-pilot), C2/N2's prompt code on the pilot stages.

  ~/c2/venv/bin/python n4b_prep.py

Reads ~/n4b/stream/obligations.jsonl (n4b_extract.py) and the snapshots (~/n4b/snap). Writes ~/n4b/prep:
  test_curated.jsonl.gz    {id, thm_name, messages, stage} for every test item of both stages (C2's curated context:
                           the declarations the ground-truth proof and statement use, in scope; file so far = the raw
                           file prefix), the only generation mode of the pilot
  train_<repo>.jsonl.gz    {id, variants: [curated, retrieved], target} for every wake item of the stage, exactly as
                           C2/N2 built the training records N3 trained on (c3_train.py draws one variant per example):
                           the file prefix with every test item's proof replaced by 'sorry' (rule L1, as C1's
                           materializer redacted wake prefixes), test declarations shown by statement only in the
                           context, retrieved = BM25 + bge-small fused (C2's Retriever and c2_embed.py)
  items.json               per item: check job fields, stage, split
  base_jobs.jsonl          the plan's baseline tactic list on every test item (trivial = closed; C1's rule), with a
                           true and a false canary statement per stage
  gt_jobs.jsonl            known-answer canary through N2's checker: the ground truth of every item (test and wake);
                           on every 13th test item the negatives sorry, done and a fresh axiom, and the ground truth
                           with a harmless helper lemma
  guard.json               rule L1 on each stage's training set separately (N2's guard: N1's text rule and the
                           LeanHoldoutGuard, each with injected leaks; exact containment of held-out proofs in prompts and
                           targets; id and statement overlaps). Held out = the test items of both pilot stages plus C1's
                           test and benchmark obligations (VeriSoftBench and its development stream)
  prep_files.sha256
"""
import gzip
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HOME = Path(os.path.expanduser('~'))
N4B = Path(os.environ.get('N4B', HOME / 'n4b'))
C1 = HOME / 'c1'
PREP = N4B / 'prep'
sys.path.insert(0, str(HOME / 'c3' / 'bin'))
sys.path.insert(0, str(HOME / 'n1' / 'bin'))
sys.path.insert(0, str(N4B / 'code'))
import c2_lib as L2  # noqa: E402
import n1_collect as N1C  # noqa: E402

MODES = ('curated', 'retrieved')
EMBED_MODEL = 'BAAI/bge-small-en-v1.5'
STAGES = ('lean4lean@n4b', 'FLT@n4b')
SEED = 20261226


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def wgz(p, lines):
    tmp = p.with_name(p.name + '.tmp')
    with gzip.open(tmp, 'wt') as f:
        f.write(''.join(l if l.endswith('\n') else l + '\n' for l in lines))
    os.replace(tmp, p)


def wjson(p, d):
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False))
    os.replace(tmp, p)


def main():
    PREP.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    obs = [json.loads(l) for l in open(N4B / 'stream' / 'obligations.jsonl')]
    by_id = {o['id']: o for o in obs}
    test = [o for s in STAGES for o in sorted((o for o in obs if o['snapshot_id'] == s and o['split'] == 'test'),
                                               key=lambda o: o['id'])]
    wake = {s: sorted((o for o in obs if o['snapshot_id'] == s and o['split'] == 'wake'), key=lambda o: o['id'])
            for s in STAGES}
    idx = {s: L2.SnapIndex(N4B / 'snap' / s) for s in STAGES}
    ret = {s: L2.Retriever(idx[s]) for s in STAGES}
    print('indexes:', {s: len(idx[s].decls) for s in STAGES}, f'{time.time() - t0:.0f}s', flush=True)

    # retrieval embeddings (C2's c2_embed.py, bge-small; documents = the Retriever's texts, queries = statements)
    emb_dir = PREP / 'emb'
    emb_dir.mkdir(exist_ok=True)
    qorder = {s: [o['id'] for o in obs if o['snapshot_id'] == s] for s in STAGES}
    if not all((emb_dir / f'{s}.npz').exists() for s in STAGES):
        items = {s: {'docs': ret[s].docs, 'queries': [by_id[i]['thm_stmt'] for i in qorder[s]]} for s in STAGES}
        (PREP / 'emb_items.json').write_text(json.dumps(items))
        (PREP / 'emb_cfg.json').write_text(json.dumps({'model': EMBED_MODEL, 'items': str(PREP / 'emb_items.json'),
                                                       'out_dir': str(emb_dir)}))
        rc = subprocess.run([sys.executable, str(HOME / 'c3' / 'bin' / 'c2_embed.py'), str(PREP / 'emb_cfg.json')]).returncode
        if rc != 0:
            raise SystemExit(f'embedding subprocess failed rc={rc}')
        (PREP / 'emb_items.json').unlink()
    import numpy as np
    qvec = {}
    for s in STAGES:
        z = np.load(emb_dir / f'{s}.npz')
        assert z['docs'].shape[0] == len(ret[s].docs) and z['queries'].shape[0] == len(qorder[s])
        ret[s].emb = z['docs']
        for k, i in enumerate(qorder[s]):
            qvec[i] = z['queries'][k]

    # rule L1 inputs: the pilot's test items are held out (by statement in training contexts, proofs redacted in
    # training prefixes); C1's held-out proofs are searched too
    norm = L2.X.norm_ws
    held_stmt, held_proofs, held_keys = {}, {}, {}
    for o in test:
        held_stmt.setdefault(o['repo'], {})[o['thm_name']] = o['thm_stmt']
        p = norm(o['ground_truth_proof'])
        if len(p) >= 40:
            held_proofs.setdefault(o['repo'], set()).add(p)
    for s in STAGES:
        I = idx[s]
        names = {o['thm_name'] for o in test if o['snapshot_id'] == s}
        held_keys[s] = {L2.decl_key(d) for d in I.decls if d['name'] in names and d['kind'] == 'theorem'}

    def prompt(o, mode, training=False):
        I = idx[o['snapshot_id']]
        ids = L2.curated_indices(I, o) if mode == 'curated' else ret[o['snapshot_id']].indices(o, 30, qvec.get(o['id']))
        if training:
            ctx = L2.render_context(I, ids, held_stmt=held_stmt.get(o['repo'], {}),
                                    held_proofs=held_proofs.get(o['repo'], set()))
            pre = L2.redact_held_out(I, o['file'], o['prefix_len'], held_keys[o['snapshot_id']])
        else:
            ctx = L2.render_context(I, ids)
            pre = o['src_up_to_decl']
        return L2.messages(L2.build_user_prompt(o, ctx, L2.file_so_far(pre))), len(ids)

    stats = {}
    lines, ns = [], []
    for o in test:
        m, n = prompt(o, 'curated')
        ns.append(n)
        lines.append(json.dumps({'id': o['id'], 'thm_name': o['thm_name'], 'messages': m, 'stage': o['snapshot_id']},
                                ensure_ascii=False))
    wgz(PREP / 'test_curated.jsonl.gz', lines)
    stats['test'] = {'n': len(lines), 'mean_context_decls': round(sum(ns) / len(ns), 2), 'no_context': sum(n == 0 for n in ns)}
    trecs = {}
    for s in STAGES:
        tl, trecs[s] = [], []
        for o in wake[s]:
            r = {'id': o['id'], 'variants': [prompt(o, m, training=True)[0] for m in MODES], 'target': L2.sft_target(o)}
            tl.append(json.dumps(r, ensure_ascii=False))
            trecs[s].append((o, r))
        wgz(PREP / f"train_{s.split('@')[0]}.jsonl.gz", tl)
        stats[f'train_{s}'] = len(tl)
    print('prompts', stats, f'{time.time() - t0:.0f}s', flush=True)

    items = {}
    for o in obs:
        items[o['id']] = {'snapshot': o['snapshot_id'], 'file': o['file'], 'prefix_len': int(o['prefix_len']),
                          'statement': o['thm_stmt'], 'decl_end': int(o['decl_end']), 'standalone': False,
                          'thm_name': o['thm_name'], 'stage': o['snapshot_id'], 'split': o['split']}
    wjson(PREP / 'items.json', items)
    F = ('snapshot', 'file', 'prefix_len', 'statement', 'decl_end', 'standalone', 'thm_name')
    bj = []
    for o in test:
        it = items[o['id']]
        bj.append({'job': 'b:' + o['id'], 'kind': 'baseline', 'snapshot': it['snapshot'], 'file': it['file'],
                   'prefix_len': it['prefix_len'], 'statement': it['statement']})
    for s in STAGES:
        o = min((x for x in test if x['snapshot_id'] == s), key=lambda x: (x['file'], x['prefix_len']))
        for tag, st in (('canary_true', 'theorem nsdt_n4b_canary_true : (2 : Nat) + 2 = 4'),
                        ('canary_false', 'theorem nsdt_n4b_canary_false : ∀ n : Nat, n + 1 = n')):
            bj.append({'job': f'{tag}:{s}', 'kind': 'baseline', 'snapshot': s, 'file': o['file'],
                       'prefix_len': o['prefix_len'], 'statement': st})
    (PREP / 'base_jobs.jsonl').write_text(''.join(json.dumps(j, ensure_ascii=False) + '\n' for j in bj))
    jobs = []
    for k, o in enumerate(test):
        it = items[o['id']]
        base = {f: it[f] for f in F}
        jobs.append(dict(base, job=f"gt|{o['id']}", kind='gt', proof=o['ground_truth_proof']))
        if k % 13 == 0:
            jobs.append(dict(base, job=f"neg_sorry|{o['id']}", kind='cand', proof=':= by\n  sorry', aux=''))
            jobs.append(dict(base, job=f"neg_done|{o['id']}", kind='cand', proof=':= by\n  done', aux=''))
            jobs.append(dict(base, job=f"neg_axiom|{o['id']}", kind='cand', proof=':= by\n  exact (n4b_canary_ax _)',
                             aux='axiom n4b_canary_ax (p : Prop) : p'))
            jobs.append(dict(base, job=f"aux_gt|{o['id']}", kind='cand', proof=o['ground_truth_proof'],
                             aux=f'theorem n4b_canary_helper_{k} : True := trivial'))
    for s in STAGES:
        for o in wake[s]:
            it = items[o['id']]
            jobs.append(dict({f: it[f] for f in F}, job=f"gtw|{o['id']}", kind='gt', proof=o['ground_truth_proof']))
    (PREP / 'gt_jobs.jsonl').write_text(''.join(json.dumps(j, ensure_ascii=False) + '\n' for j in jobs))

    g = {s: guard(obs, test, trecs[s]) for s in STAGES}
    g['passes'] = all(g[s]['passes'] for s in STAGES)
    wjson(PREP / 'guard.json', g)
    files = sorted(p for p in PREP.iterdir() if p.is_file() and p.name != 'prep_files.sha256')
    (PREP / 'prep_files.sha256').write_text(''.join(f'{sha(p.read_bytes())}  {p.name}\n' for p in files))
    (N4B / 'done').mkdir(exist_ok=True)
    (N4B / 'done' / 'prep').write_text(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    print(json.dumps({'stats': stats, 'guard': {s: {k: v for k, v in g[s].items() if not isinstance(v, (list, dict))}
                                                for s in STAGES}, 'passes': g['passes'],
                      'seconds': round(time.time() - t0)}, indent=1))


def c1_held():
    p = C1 / 'stream' / 'obligations.jsonl'
    if not p.exists():
        return []
    out = []
    for l in open(p):
        o = json.loads(l)
        if o['split'] in ('test', 'benchmark') and (o.get('ground_truth_proof') or '').strip():
            o['repo'] = o['snapshot_id'].split('@')[0]
            out.append(o)
    return out


def guard(obs, test, trecs):
    """N2's guard (n2_prep.guard) on one stage's training set, whole items only. Held out: both pilot stages' test items
    and C1's test/benchmark obligations. (a) N1's rule on the item's own text (statement key equal to a held-out key;
    target containing a held-out proof of >= MIN_PIECE chars), with 200 injected held-out proofs and 200 test
    statements; (b) the LeanHoldoutGuard on both prompt variants and the target, with 200 injected held-out proofs
    (any and distinctive); exact containment of held-out proofs (>= 40 chars) in prompts and targets; overlaps."""
    norm, MIN = N1C.norm, N1C.MIN_PIECE
    c1h = c1_held()
    held = [o for o in test] + c1h
    held_proofs = sorted({N1C.strip_proof(o['ground_truth_proof']) for o in held} - {''})
    held_proofs = [p for p in held_proofs if len(p) >= MIN]
    held_keys = {N1C.stmt_key_whole(o['thm_stmt']) for o in held}
    needles = sorted(set(held_proofs), key=len)

    def raises_a(text, key):
        if key in held_keys:
            return 'statement'
        t = norm(text)
        for nd in needles:
            if nd in t:
                return 'contains_held_out'
        return None

    res = {'examples': len(trecs), 'held_out_items': len(held), 'held_out_pilot_test': len(test),
           'held_out_c1': len(c1h), 'held_out_proofs': len(held_proofs), 'held_out_statement_keys': len(held_keys),
           'min_piece_chars': MIN}
    ra = [(o['id'], raises_a(r['target'], N1C.stmt_key_whole(o['thm_stmt']))) for o, r in trecs]
    res['n1_rule_raised'] = sum(1 for _, w in ra if w)
    res['n1_rule_raised_items'] = [{'id': i, 'why': w} for i, w in ra if w]
    rng = random.Random(SEED)
    inj = Counter()
    for nd in rng.sample(held_proofs, min(200, len(held_proofs))):
        o, r = rng.choice(trecs)
        inj[('held_out_proof', 'raised' if raises_a(r['target'] + '\n  ' + nd, N1C.stmt_key_whole(o['thm_stmt'])) else 'missed')] += 1
    tkeys = sorted({N1C.stmt_key_whole(o['thm_stmt']) for o in test})
    for key in [tkeys[rng.randrange(len(tkeys))] for _ in range(200)]:
        o, r = rng.choice(trecs)
        inj[('test_statement', 'raised' if raises_a(r['target'], key) else 'missed')] += 1
    res['n1_rule_injected'] = {f'{t}:{w}': n for (t, w), n in sorted(inj.items())}
    from nsdt_fv.data.holdout import LeakError, LeanHoldoutGuard   # noqa: E402
    from nsdt_fv.data.schemas import to_internal_names             # noqa: E402
    gobs = [to_internal_names(dict(o)) for o in obs] + [to_internal_names(dict(o)) for o in c1h]
    gd = LeanHoldoutGuard(gobs, dev_projects=sorted({o['repo'] for o in obs} | {o['repo'] for o in c1h}))
    raised, ritems = 0, []
    for o, r in trecs:
        for mode, msgs in zip(MODES, r['variants']):
            ex = {'kind': 'wake', 'statement': o['thm_stmt'], 'source': 'human', 'source_ids': [o['id']],
                  'input': '\n'.join(m['content'] for m in msgs), 'target': r['target']}
            try:
                gd.check(ex)
            except LeakError as e:
                raised += 1
                ritems.append({'id': o['id'], 'mode': mode, 'rule': e.rule, 'detail': str(e.detail)[:160]})
    distinctive = set(gd.shingles.tag.values()) | {t for d in gd.exact.by_len.values() for t in d.values()}
    hp_items = [x for x in held if (x.get('ground_truth_proof') or '').strip()]
    dheld = [x for x in hp_items if x['id'] in distinctive]
    pos = Counter()
    for j in range(200):
        o, r = trecs[(j * 7919) % len(trecs)]
        for pool, name in ((hp_items, 'any_held_out_proof'), (dheld, 'distinctive_held_out_proof'),
                           ([x for x in dheld if x in test], 'distinctive_pilot_test_proof')):
            if not pool:
                continue
            h = pool[(j * 104729) % len(pool)]
            ex = {'kind': 'wake', 'statement': o['thm_stmt'], 'source': 'human', 'source_ids': [o['id']],
                  'input': '\n'.join(m['content'] for m in r['variants'][0]) + '\n' + h['thm_stmt'] + ' ' +
                  h['ground_truth_proof'], 'target': r['target']}
            pos[name + ':n'] += 1
            try:
                gd.check(ex)
            except LeakError:
                pos[name + ':raised'] += 1
    res.update(lean_guard_examples=2 * len(trecs), lean_guard_raised=raised, lean_guard_raised_items=ritems,
               lean_guard_injected=dict(pos), distinctive_held_out_proofs=gd.n_distinctive_proofs)
    hp = {x['id']: L2.X.norm_ws(x['ground_truth_proof']) for x in hp_items}
    hp = {k: v for k, v in hp.items() if len(v) >= 40}
    contain = []
    for o, r in trecs:
        pr = L2.X.norm_ws(' '.join(m['content'] for v in r['variants'] for m in v))
        tg = L2.X.norm_ws(r['target'])
        for hid, p in hp.items():
            if p in pr or p in tg:
                contain.append({'train_id': o['id'], 'held_id': hid, 'where': 'prompt' if p in pr else 'target'})
    test_ids = {o['id'] for o in test}
    test_stmt = {norm(o['thm_stmt']) for o in test}
    res.update(held_out_proofs_searched=len(hp), held_out_proof_containments=contain, n_containments=len(contain),
               train_ids_in_test=len({o['id'] for o, _ in trecs} & test_ids),
               train_statements_equal_to_test=sum(norm(o['thm_stmt']) in test_stmt for o, _ in trecs))
    res['passes'] = (res['n1_rule_raised'] == 0 and raised == 0 and not contain and res['train_ids_in_test'] == 0 and
                     res['train_statements_equal_to_test'] == 0 and
                     all(v == 0 for kk, v in res['n1_rule_injected'].items() if kk.endswith(':missed')))
    return res


if __name__ == '__main__':
    main()


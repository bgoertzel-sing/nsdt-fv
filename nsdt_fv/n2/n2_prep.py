#!/usr/bin/env python3
"""N2 preparation on the pod (order t-2026-12-23-nsdt-fv-n2-g1-retry; docs/N_PLAN.md sections 2 and 2a).

  ~/c2/venv/bin/python n2_prep.py            (writes ~/n2/prep; resumable: the embedding step is skipped if done)

Reads C1's stream (~/c1/stream/obligations.jsonl) and snapshots (~/c1/snap), C2's prompts and embeddings (~/c2/prep:
test_<mode>.jsonl.gz, train.jsonl.gz, emb/<snap>.npz), N1's extraction rows (~/n1/extract/rows.jsonl, statement and
piece text of the finer obligations) and the N2 sets (~/n2/sets.json = runs/N2/sets.json). Writes ~/n2/prep:
  test_<mode>.jsonl.gz       {id, thm_name, messages, stage, kind} for every N2 test item (test_whole, test_finer and
                             both trivial strata), in the seeded generation order of sets.json
  test_<mode>_q<k>.jsonl.gz  the four quarters of that order (B0/B1 interleaving, amendment 4)
  train_b6.jsonl.gz          {id, variants: [curated, retrieved], target}: train_whole (C2's training records,
                             unchanged) + train_finer (built here the same way)
  items.json                 per test item the check job fields (snapshot, file, prefix_len, statement, decl_end,
                             standalone, thm_name), kind, set, stage, parent
  gt_jobs.jsonl              known-answer canary through the production checker: every test item's ground truth must
                             pass; 'sorry' and 'done' negatives and a ground truth with a helper lemma on every 13th
  guard.json                 rule L1 on the final training set: N1's rule (statement keys, held-out proofs and
                             distinctive test pieces in the whole example text) and the LeanHoldoutGuard (C1/C3), each
                             with injected leaks; exact containment search; id and statement overlaps
  prep_files.sha256
Finer prompts are built as C2 builds whole ones (c2_lib): the parent's repository, module and file prefix (C1's
src_up_to_decl: raw for test parents, L1-redacted for wake parents), the context in the parent's scope (curated: the
declarations the parent's proof and statement use; retrieved: BM25 + bge-small fused retrieval on the standalone
statement), and the standalone statement. The parent declaration is never in the context (it is not before its own
prefix) and its proof is not in the file prefix. Training targets: c2_lib.sft_target with the ground-truth piece.
"""
import gzip
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HOME = Path(os.path.expanduser('~'))
C1, C2, C3 = HOME / 'c1', HOME / 'c2', HOME / 'c3'
N2 = Path(os.environ.get('N2', HOME / 'n2'))
PREP = N2 / 'prep'
sys.path.insert(0, str(C3 / 'bin'))
sys.path.insert(0, str(HOME / 'n1' / 'bin'))
import c2_lib as L2  # noqa: E402
import n1_collect as N1C  # noqa: E402  (N1's rule L1 helpers: norm, strip_proof, stmt_key_whole, MIN_PIECE)

MODES = ('curated', 'retrieved')
EMBED_MODEL = 'BAAI/bge-small-en-v1.5'
TEST_SETS = ('test_whole', 'test_finer', 'test_whole_trivial', 'test_finer_trivial')
SEED = 20261223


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


def thm_name_of(stmt):
    """'theorem CBinding.n1_ab.{u_1}\n ...' -> 'CBinding.n1_ab'"""
    tok = stmt.split()[1]
    return tok.split('.{')[0]


def finer_rows():
    """N1's extraction rows of kind item, last row per id (as n1_collect: a restarted parent is redone)."""
    last = {}
    for x in open(HOME / 'n1' / 'extract' / 'rows.jsonl'):
        if x.strip():
            r = json.loads(x)
            if r.get('row') == 'item':
                last[r['id']] = r
    return last


def gt_proof(r):
    return (':= by\n' if r['proof_kind'] == 'tactic' else ':=\n') + r['piece']


def main():
    PREP.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    sets = json.loads((N2 / 'sets.json').read_text())
    stages = sets['stages']
    S = {k: {s: v for s, v in d['ids'].items()} for k, d in sets['sets'].items()}
    set_of, stage_of = {}, {}
    for k, d in S.items():
        for s, v in d.items():
            for i in v:
                set_of[i], stage_of[i] = k, s
    order = sets['generation_order']['ids']
    test_ids = [i for k in TEST_SETS for v in S[k].values() for i in v]
    assert sorted(order) == sorted(test_ids), 'generation order is not the test set'
    train_whole = [i for s in stages for i in S['train_whole'][s]]
    train_finer = [i for s in stages for i in S['train_finer'][s]]

    obs = [json.loads(l) for l in open(C1 / 'stream' / 'obligations.jsonl')]
    for o in obs:
        o['repo'] = o['snapshot_id'].split('@')[0]
    by_id = {o['id']: o for o in obs}
    fr = finer_rows()
    finer_ids = [i for i in test_ids if '#' in i] + train_finer
    missing = [i for i in finer_ids if i not in fr or fr[i].get('result') != 'pass']
    assert not missing, ('finer items without a passing extraction row', missing[:5])

    def pseudo(i):
        """The finer item as a C1-style obligation (the parent's fields, the standalone statement and piece)."""
        r = fr[i]
        p = dict(by_id[r['parent']])
        assert p['snapshot_id'] == r['snapshot'] and p['file'] == r['file'] and int(p['prefix_len']) == int(r['prefix_len'])
        p.update(id=i, thm_stmt=r['statement'], thm_name=thm_name_of(r['statement']), ground_truth_proof=gt_proof(r),
                 parent=r['parent'])
        return p

    fob = {i: pseudo(i) for i in finer_ids}
    snaps = sorted({fob[i]['snapshot_id'] for i in fob})
    idx = {s: L2.SnapIndex(C1 / 'snap' / s) for s in snaps}
    ret = {s: L2.Retriever(idx[s]) for s in snaps}
    print('indexes:', {s: len(idx[s].decls) for s in snaps}, f'{time.time() - t0:.0f}s', flush=True)

    # query embeddings of the finer statements (same model and query instruction as C2's c2_embed.py); C2's document
    # embeddings of each snapshot are reused, so the retrieval is C2's
    emb_dir = PREP / 'emb_finer'
    emb_dir.mkdir(exist_ok=True)
    qorder = {s: [i for i in finer_ids if fob[i]['snapshot_id'] == s] for s in snaps}
    if not all((emb_dir / f'{s}.npz').exists() for s in snaps):
        items = {s: {'docs': [], 'queries': [fob[i]['thm_stmt'] for i in qorder[s]]} for s in snaps}
        (PREP / 'emb_items.json').write_text(json.dumps(items))
        (PREP / 'emb_cfg.json').write_text(json.dumps({'model': EMBED_MODEL, 'items': str(PREP / 'emb_items.json'),
                                                       'out_dir': str(emb_dir)}))
        rc = subprocess.run([sys.executable, str(C3 / 'bin' / 'c2_embed.py'), str(PREP / 'emb_cfg.json')]).returncode
        if rc != 0:
            raise SystemExit(f'embedding subprocess failed rc={rc}')
    import numpy as np
    qvec = {}
    for s in snaps:
        z = np.load(emb_dir / f'{s}.npz')
        d = np.load(C2 / 'prep' / 'emb' / f'{s}.npz')
        assert d['docs'].shape[0] == len(ret[s].docs), (s, d['docs'].shape, len(ret[s].docs))
        assert z['queries'].shape[0] == len(qorder[s])
        ret[s].emb = d['docs']
        for k, i in enumerate(qorder[s]):
            qvec[i] = z['queries'][k]

    # rule L1 for training prompts (as c2_prep): held-out declarations appear in a training context by statement only
    held = [x for x in obs if x['split'] in ('test', 'benchmark') and (x.get('ground_truth_proof') or '').strip()]
    held_stmt, held_proofs = {}, {}
    for x in held:
        held_stmt.setdefault(x['repo'], {})[x['thm_name']] = x['thm_stmt']
        p = L2.X.norm_ws(x['ground_truth_proof'])
        if len(p) >= 40:
            held_proofs.setdefault(x['repo'], set()).add(p)

    def prompt(o, mode, training=False):
        I = idx[o['snapshot_id']]
        ids = L2.curated_indices(I, o) if mode == 'curated' else ret[o['snapshot_id']].indices(o, 30, qvec.get(o['id']))
        if training:
            ctx = L2.render_context(I, ids, held_stmt=held_stmt.get(o['repo'], {}),
                                    held_proofs=held_proofs.get(o['repo'], set()))
        else:
            ctx = L2.render_context(I, ids)
        return L2.messages(L2.build_user_prompt(o, ctx, L2.file_so_far(o['src_up_to_decl'])))

    # ---- test prompts, seeded order
    c2test = {m: {} for m in MODES}
    for m in MODES:
        for l in gzip.open(C2 / 'prep' / f'test_{m}.jsonl.gz', 'rt'):
            r = json.loads(l)
            c2test[m][r['id']] = r
    stats = Counter()
    for m in MODES:
        lines = []
        for i in order:
            if '#' in i:
                o = fob[i]
                rec = {'id': i, 'thm_name': o['thm_name'], 'messages': prompt(o, m)}
            else:
                r = c2test[m][i]
                rec = {'id': i, 'thm_name': r['thm_name'], 'messages': r['messages']}
            rec.update(stage=stage_of[i], set=set_of[i])
            lines.append(json.dumps(rec, ensure_ascii=False))
        wgz(PREP / f'test_{m}.jsonl.gz', lines)
        q = (len(lines) + 3) // 4
        for k in range(4):
            wgz(PREP / f'test_{m}_q{k + 1}.jsonl.gz', lines[k * q:(k + 1) * q])
        stats[f'test_{m}'] = len(lines)

    # ---- items (check job fields)
    items = {}
    for i in order:
        if '#' in i:
            o = fob[i]
            items[i] = {'snapshot': o['snapshot_id'], 'file': o['file'], 'prefix_len': int(o['prefix_len']),
                        'statement': o['thm_stmt'], 'decl_end': None, 'standalone': True, 'thm_name': o['thm_name'],
                        'kind': i.split('#')[1].rstrip('0123456789'), 'parent': o['parent'], 'gt': o['ground_truth_proof']}
        else:
            o = by_id[i]
            items[i] = {'snapshot': o['snapshot_id'], 'file': o['file'], 'prefix_len': int(o['prefix_len']),
                        'statement': o['thm_stmt'], 'decl_end': int(o['decl_end']) if o.get('decl_end') else None,
                        'standalone': False, 'thm_name': o['thm_name'], 'kind': 'whole', 'parent': i,
                        'gt': o['ground_truth_proof']}
        items[i].update(set=set_of[i], stage=stage_of[i])
    wjson(PREP / 'items.json', items)

    # ---- canary jobs (exact production path: n2_check.py on the same job fields)
    jobs = []
    for k, i in enumerate(order):
        it = items[i]
        base = {f: it[f] for f in ('snapshot', 'file', 'prefix_len', 'statement', 'decl_end', 'standalone', 'thm_name')}
        jobs.append(dict(base, job=f'gt|{i}', kind='gt', proof=it['gt']))
        if k % 13 == 0:
            jobs.append(dict(base, job=f'neg_sorry|{i}', kind='cand', proof=':= by\n  sorry', aux=''))
            jobs.append(dict(base, job=f'neg_done|{i}', kind='cand', proof=':= by\n  done', aux=''))
            jobs.append(dict(base, job=f'neg_axiom|{i}', kind='cand', proof=':= by\n  exact (n2_canary_ax _)',
                             aux=f'axiom n2_canary_ax (p : Prop) : p'))
            jobs.append(dict(base, job=f'aux_gt|{i}', kind='cand', proof=it['gt'],
                             aux=f'theorem n2_canary_helper_{k} : True := trivial'))
    (PREP / 'gt_jobs.jsonl').write_text('\n'.join(json.dumps(j, ensure_ascii=False) for j in jobs) + '\n')

    # ---- training file
    raw = {}
    for line in gzip.open(C2 / 'prep' / 'train.jsonl.gz', 'rt'):
        r = json.loads(line)
        raw[r['id']] = (line, r)
    tl, trecs = [], []
    for i in train_whole:
        line, r = raw[i]
        tl.append(line)
        trecs.append(('whole', by_id[i], r))
    for i in train_finer:
        o = fob[i]
        r = {'id': i, 'variants': [prompt(o, m, training=True) for m in MODES], 'target': L2.sft_target(o)}
        tl.append(json.dumps(r, ensure_ascii=False))
        trecs.append(('finer', o, r))
    wgz(PREP / 'train_b6.jsonl.gz', tl)
    stats['train_whole'], stats['train_finer'] = len(train_whole), len(train_finer)

    # ---- rule L1 on the final training set
    g = guard(obs, by_id, fr, trecs, set(test_ids))
    wjson(PREP / 'guard.json', g)
    files = sorted(p for p in PREP.iterdir() if p.is_file() and p.name != 'prep_files.sha256')
    (PREP / 'prep_files.sha256').write_text(''.join(f'{sha(p.read_bytes())}  {p.name}\n' for p in files))
    (N2 / 'done').mkdir(exist_ok=True)
    (N2 / 'done' / 'prep').write_text(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    print(json.dumps({'stats': dict(stats), 'guard': {k: v for k, v in g.items() if not isinstance(v, list)},
                      'seconds': round(time.time() - t0)}, indent=1))


def guard(obs, by_id, fr, trecs, test_ids):
    """Rule L1 on every training example (both prompt variants and the target).
    (a) N1's rule (n1_collect), on the item's own text as N1 defined it: statement key equal to a held-out key
        (test/benchmark whole, every test finer candidate), or the target (statement + proof) containing a held-out
        proof or a distinctive held-out test piece (>= MIN_PIECE characters, whitespace-normalised). (Run 1 also ran
        it over the prompts: 106 matches, all distinctive test pieces in non-held-out prefix/context text; see
        docs/N_PLAN.md 2a amendment 2b.) Held-out whole proofs are searched in prompts and targets separately below.
    (b) the LeanHoldoutGuard (C1-prep/C1, as C3 ran it) on each example.
    Each with injected leaks into real training examples (seed 20261223): held-out proofs, distinctive test pieces,
    and (a) a test statement as the item's own statement."""
    norm, MIN = N1C.norm, N1C.MIN_PIECE
    held_proofs = sorted({N1C.strip_proof(o['ground_truth_proof']) for o in obs if o['split'] in ('test', 'benchmark')
                          and o.get('ground_truth_proof')} - {''})
    held_proofs = [p for p in held_proofs if len(p) >= MIN]
    test_rows = [r for r in fr.values() if r['split'] == 'test']
    held_pieces = sorted({norm(r['piece']) for r in test_rows if len(norm(r['piece'])) >= MIN})
    held_keys = {r['stmt_key_sha'] for r in test_rows if 'stmt_key_sha' in r}
    held_keys |= {N1C.stmt_key_whole(o['thm_stmt']) for o in obs if o['split'] in ('test', 'benchmark')}
    needles = sorted(set(held_proofs) | set(held_pieces), key=len)

    def key_of(kind, o):
        return fr[o['id']]['stmt_key_sha'] if kind == 'finer' else N1C.stmt_key_whole(o['thm_stmt'])

    def text_of(r):
        return r['target']          # N1's rule on the item's own text: the target is its statement and proof

    def raises_a(text, key):
        if key in held_keys:
            return 'statement'
        t = norm(text)
        for nd in needles:
            if nd in t:
                return 'contains_held_out'
        return None

    res = {'examples': len(trecs), 'by_kind': dict(Counter(k for k, _, _ in trecs)), 'min_piece_chars': MIN,
           'held_out_proofs': len(held_proofs), 'held_out_distinctive_pieces': len(held_pieces),
           'held_out_statement_keys': len(held_keys)}
    ra = [(o['id'], raises_a(text_of(r), key_of(k, o))) for k, o, r in trecs]
    res['n1_rule_raised'] = sum(1 for _, w in ra if w)
    res['n1_rule_raised_items'] = [{'id': i, 'why': w} for i, w in ra if w]
    rng = random.Random(SEED)
    inj = Counter()
    for typ, pool in (('held_out_proof', held_proofs), ('distinctive_test_piece', held_pieces)):
        for nd in rng.sample(pool, min(200, len(pool))):
            k, o, r = rng.choice(trecs)
            inj[(typ, 'raised' if raises_a(text_of(r) + '\n  ' + nd, key_of(k, o)) else 'missed')] += 1
    for key in rng.sample(sorted({r['stmt_key_sha'] for r in test_rows}), 200):
        k, o, r = rng.choice(trecs)
        inj[('test_statement', 'raised' if raises_a(text_of(r), key) else 'missed')] += 1
    res['n1_rule_injected'] = {f'{t}:{w}': n for (t, w), n in sorted(inj.items())}
    # (b) LeanHoldoutGuard
    sys.path.insert(0, str(C2 / 'code'))
    from nsdt_fv.data.holdout import LeakError, LeanHoldoutGuard   # noqa: E402
    from nsdt_fv.data.schemas import to_internal_names             # noqa: E402
    gd = LeanHoldoutGuard([to_internal_names(o) for o in obs], dev_projects=sorted({o['repo'] for o in obs}))
    raised, items = 0, []
    for k, o, r in trecs:
        for mode, msgs in zip(MODES, r['variants']):
            ex = {'kind': 'wake', 'statement': o['thm_stmt'], 'source': 'human', 'source_ids': [o['id']],
                  'input': '\n'.join(m['content'] for m in msgs), 'target': r['target']}
            try:
                gd.check(ex)
            except LeakError as e:
                raised += 1
                items.append({'id': o['id'], 'mode': mode, 'rule': e.rule, 'detail': str(e.detail)[:160]})
    held = [x for x in obs if x['split'] in ('test', 'benchmark') and (x.get('ground_truth_proof') or '').strip()]
    distinctive = set(gd.shingles.tag.values()) | {t for d in gd.exact.by_len.values() for t in d.values()}
    dheld = [x for x in held if x['id'] in distinctive]
    pos = Counter()
    for j in range(200):
        k, o, r = trecs[(j * 7919) % len(trecs)]
        for pool, name in ((held, 'any_held_out_proof'), (dheld, 'distinctive_held_out_proof')):
            h = pool[(j * 104729) % len(pool)]
            ex = {'kind': 'wake', 'statement': o['thm_stmt'], 'source': 'human', 'source_ids': [o['id']],
                  'input': '\n'.join(m['content'] for m in r['variants'][0]) + '\n' + h['thm_stmt'] + ' ' +
                  h['ground_truth_proof'], 'target': r['target']}
            pos[name + ':n'] += 1
            try:
                gd.check(ex)
            except LeakError:
                pos[name + ':raised'] += 1
    res.update(lean_guard_examples=2 * len(trecs), lean_guard_raised=raised, lean_guard_raised_items=items,
               lean_guard_injected=dict(pos))
    # exact containment of held-out whole proofs (>= 40 chars, as C2/C3) and overlaps
    hp = {x['id']: L2.X.norm_ws(x['ground_truth_proof']) for x in held}
    hp = {k: v for k, v in hp.items() if len(v) >= 40}
    contain = []
    for k, o, r in trecs:
        pr = L2.X.norm_ws(' '.join(m['content'] for v in r['variants'] for m in v))
        tg = L2.X.norm_ws(r['target'])
        for hid, p in hp.items():
            if p in pr or p in tg:
                contain.append({'train_id': o['id'], 'held_id': hid, 'where': 'prompt' if p in pr else 'target'})
    tr_ids = {o['id'] for _, o, _ in trecs}
    test_stmt = {norm(by_id[i]['thm_stmt']) for i in test_ids if '#' not in i} | \
        {norm(fr[i]['statement']) for i in test_ids if '#' in i}
    res.update(held_out_proof_containments=contain, n_containments=len(contain),
               train_ids_in_test=len(tr_ids & test_ids),
               train_statements_equal_to_test=sum(norm(o['thm_stmt']) in test_stmt for _, o, _ in trecs),
               train_finer_parent_not_wake=sum(1 for k, o, _ in trecs if k == 'finer' and by_id[o['parent']]['split'] != 'wake'))
    res['passes'] = (res['n1_rule_raised'] == 0 and raised == 0 and not contain and res['train_ids_in_test'] == 0 and
                     res['train_statements_equal_to_test'] == 0 and
                     all(v == 0 for kk, v in res['n1_rule_injected'].items() if kk.endswith(':missed')))
    return res


if __name__ == '__main__':
    main()

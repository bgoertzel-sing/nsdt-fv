#!/usr/bin/env python3
"""C2 preparation on the pod (pod port of the notebook's "stream, indexes, retrieval, prompts" cell).

Reads C1's stream (~/c1/stream/obligations.jsonl, stream.json) and the eight built snapshots (~/c1/snap/<snap>), and
writes under ~/c2/prep:
  test_curated.jsonl.gz, test_retrieved.jsonl.gz   {id, thm_name, messages}   (the 523 in-window test obligations)
  train.jsonl.gz                                   {id, variants: [curated, retrieved], target}  (the 2,068 wake)
  test_sets.json                                   stage -> test ids (stream order), wake ids, set hashes
  prompt_stats.json, prompt_hashes.json            context sizes; sha256 of every prompt file and of each record
  guard.json                                       LeanHoldoutGuard (C1-prep/C1) run on every training example
  emb/<snap>.npz                                   bge-small embeddings (subprocess c2_embed.py on the GPU)
  gt_jobs.jsonl                                    known-answer canary jobs for c2_check.py (ground truth, negatives)
Resumable: each output is written once (atomic rename) and skipped if present.

Usage: python c2_prep.py [--embed-python PY]
"""
import argparse
import gzip
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import c2_lib as L2  # noqa: E402

HOME = Path(os.path.expanduser('~'))
C1 = Path(os.environ.get('C1', HOME / 'c1'))
C2 = Path(os.environ.get('C2', HOME / 'c2'))
PREP = C2 / 'prep'
EMBED_MODEL = 'BAAI/bge-small-en-v1.5'
MODES = ('curated', 'retrieved')


def sha(b):
    return hashlib.sha256(b).hexdigest()


def atomic_write(p, data, gz=False):
    tmp = p.with_name(p.name + '.tmp')
    if gz:
        with gzip.open(tmp, 'wt') as f:
            f.write(data)
    else:
        tmp.write_text(data)
    os.replace(tmp, p)


def load_stream():
    obs = [json.loads(l) for l in open(C1 / 'stream' / 'obligations.jsonl')]
    st = json.loads((C1 / 'stream' / 'stream.json').read_text())
    stage_order = [s[0] for s in st['stages']]
    for o in obs:
        o['repo'] = o['snapshot_id'].split('@')[0]
    return obs, stage_order


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--embed-python', default=sys.executable)
    a = ap.parse_args()
    PREP.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    obs, stage_order = load_stream()
    by_id = {o['id']: o for o in obs}
    test_by_stage = {s: sorted(o['id'] for o in obs if o['snapshot_id'] == s and o['split'] == 'test')
                     for s in stage_order}
    wake = [o for s in stage_order for o in sorted((o for o in obs if o['snapshot_id'] == s and o['split'] == 'wake'),
                                                    key=lambda o: o['id'])]
    test = [by_id[i] for s in stage_order for i in test_by_stage[s]]
    ts = {'stages': stage_order, 'test_by_stage': test_by_stage, 'wake_ids': [o['id'] for o in wake],
          'n_test': len(test), 'n_wake': len(wake),
          'test_set_sha256': sha(json.dumps([o['id'] for o in test]).encode()),
          'wake_set_sha256': sha(json.dumps([o['id'] for o in wake]).encode()),
          'test_wake_overlap_ids': sorted({o['id'] for o in test} & {o['id'] for o in wake})}
    atomic_write(PREP / 'test_sets.json', json.dumps(ts, indent=1))
    print(f"{len(test)} test obligations in {len(stage_order)} stages; {len(wake)} wake", flush=True)

    snaps = sorted({o['snapshot_id'] for o in test + wake})
    idx = {s: L2.SnapIndex(C1 / 'snap' / s) for s in snaps}
    ret = {s: L2.Retriever(idx[s]) for s in snaps}
    print('indexes:', {s: len(idx[s].decls) for s in snaps}, f'{time.time() - t0:.0f}s', flush=True)

    # embeddings: every declaration of each snapshot, every test and wake statement as a query (GPU subprocess)
    qorder = {s: [o['id'] for o in test + wake if o['snapshot_id'] == s] for s in snaps}
    emb_dir = PREP / 'emb'
    emb_dir.mkdir(exist_ok=True)
    if not all((emb_dir / f'{s}.npz').exists() for s in snaps):
        items = {s: {'docs': ret[s].docs, 'queries': [by_id[i]['thm_stmt'] for i in qorder[s]]} for s in snaps}
        (PREP / 'emb_items.json').write_text(json.dumps(items))
        (PREP / 'emb_cfg.json').write_text(json.dumps({'model': EMBED_MODEL, 'items': str(PREP / 'emb_items.json'),
                                                       'out_dir': str(emb_dir)}))
        rc = subprocess.run([a.embed_python, str(HERE / 'c2_embed.py'), str(PREP / 'emb_cfg.json')]).returncode
        if rc != 0:
            raise SystemExit(f'embedding subprocess failed rc={rc}')
    import numpy as np
    qvec = {}
    for s in snaps:
        z = np.load(emb_dir / f'{s}.npz')
        assert z['docs'].shape[0] == len(ret[s].docs), (s, z['docs'].shape, len(ret[s].docs))
        assert z['queries'].shape[0] == len(qorder[s])
        ret[s].emb = z['docs']
        for i, oid in enumerate(qorder[s]):
            qvec[oid] = z['queries'][i]

    # rule L1 for training prompts: held-out declarations (test or benchmark obligations of any window of the same
    # repository) appear in a training prompt's context by their statement only (first run: 113+30 context entries of
    # iris-lean instances proved with 'where' carried the held-out proof, because the parser showed instances in full)
    norm = L2.X.norm_ws
    held = [x for x in obs if x['split'] in ('test', 'benchmark') and (x.get('ground_truth_proof') or '').strip()]
    held_stmt = {}
    for x in held:
        held_stmt.setdefault(x['repo'], {})[x['thm_name']] = x['thm_stmt']
    held_proofs = {}
    for x in held:
        p = norm(x['ground_truth_proof'])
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
        # file so far: C1's src_up_to_decl (raw for test, L1-redacted for wake)
        return L2.messages(L2.build_user_prompt(o, ctx, L2.file_so_far(o['src_up_to_decl']))), len(ids)

    stats, hashes = {}, {'records': {}}
    for mode in MODES:
        p = PREP / f'test_{mode}.jsonl.gz'
        ns, lines = [], []
        for o in test:
            m, n = prompt(o, mode)
            ns.append(n)
            rec = {'id': o['id'], 'thm_name': o['thm_name'], 'messages': m}
            lines.append(json.dumps(rec, ensure_ascii=False))
            hashes['records'].setdefault(mode, {})[o['id']] = sha(json.dumps(m, ensure_ascii=False).encode())[:16]
        if not p.exists():
            atomic_write(p, '\n'.join(lines) + '\n', gz=True)
        stats[mode] = {'mean_context_decls': round(sum(ns) / len(ns), 2), 'no_context': sum(n == 0 for n in ns),
                       'n': len(ns)}
        print(mode, stats[mode], flush=True)
    p = PREP / 'train.jsonl.gz'
    train_lines, train_recs = [], []
    for o in wake:
        v = [prompt(o, mode, training=True)[0] for mode in MODES]
        rec = {'id': o['id'], 'variants': v, 'target': L2.sft_target(o)}
        train_recs.append(rec)
        train_lines.append(json.dumps(rec, ensure_ascii=False))
    if not p.exists():
        atomic_write(p, '\n'.join(train_lines) + '\n', gz=True)
    stats['train'] = {'n': len(train_recs)}

    # ---- rule L1: the hold-out guard on every training example (both prompt variants and the target)
    sys.path.insert(0, str(C2 / 'code'))
    from nsdt_fv.data.holdout import LeakError, LeanHoldoutGuard   # noqa: E402
    from nsdt_fv.data.schemas import to_internal_names             # noqa: E402
    internal = [to_internal_names(o) for o in obs]
    guard = LeanHoldoutGuard(internal, dev_projects=sorted({o['repo'] for o in obs}))
    g = {'examples': 0, 'raised': 0, 'raised_items': [], 'by_variant': Counter()}
    for rec, o in zip(train_recs, wake):
        for mode, msgs in zip(MODES, rec['variants']):
            ex = {'kind': 'wake', 'statement': o['thm_stmt'], 'source': 'human', 'source_ids': [o['id']],
                  'input': '\n'.join(m['content'] for m in msgs), 'target': rec['target']}
            g['examples'] += 1
            g['by_variant'][mode] += 1
            try:
                guard.check(ex)
            except LeakError as e:
                g['raised'] += 1
                g['raised_items'].append({'id': o['id'], 'mode': mode, 'rule': e.rule, 'detail': str(e.detail)[:160]})
    # positive controls: a training example with a held-out proof pasted into its prompt must raise. 'all': any
    # held-out proof; 'distinctive': proofs the guard can tell apart from non-held-out text (its shingle/exact tags)
    distinctive = set(guard.shingles.tag.values()) | {t for d in guard.exact.by_len.values() for t in d.values()}
    pos = {'n': 0, 'raised': 0, 'distinctive_n': 0, 'distinctive_raised': 0}
    dheld = [x for x in held if x['id'] in distinctive]
    for k, (rec, o) in enumerate(zip(train_recs[:200], wake[:200])):
        for pool, key in ((held, ''), (dheld, 'distinctive_')):
            if not pool:
                continue
            h = pool[(k * 7919) % len(pool)]
            ex = {'kind': 'wake', 'statement': o['thm_stmt'], 'source': 'human', 'source_ids': [o['id']],
                  'input': '\n'.join(m['content'] for m in rec['variants'][0]) + '\n' + h['thm_stmt'] + ' ' +
                  h['ground_truth_proof'], 'target': rec['target']}
            pos[key + 'n'] += 1
            try:
                guard.check(ex)
            except LeakError:
                pos[key + 'raised'] += 1
    # exact containment checks, independent of the guard's tokenization: no held-out proof text (>= 40 characters,
    # whitespace-normalized) occurs in any training prompt or target, and no training id or statement is a test one
    held_proof_by_id = {x['id']: norm(x['ground_truth_proof']) for x in held if len(norm(x['ground_truth_proof'])) >= 40}
    own = {o['id']: norm(o['ground_truth_proof']) for o in wake}
    contain = []
    for rec in train_recs:
        blob = norm(' '.join(m['content'] for v in rec['variants'] for m in v))
        tgt = norm(rec['target'])
        for hid, hp in held_proof_by_id.items():
            if hp in blob:
                contain.append({'train_id': rec['id'], 'held_id': hid, 'where': 'prompt'})
            elif hp in tgt:
                # the wake obligation's own human proof contains the same text (e.g. two lemmas with one proof)
                contain.append({'train_id': rec['id'], 'held_id': hid, 'where': 'target',
                                'own_proof_contains_it': hp in own[rec['id']]})
    test_stmt = {norm(x['thm_stmt']) for x in test}
    g.update(by_variant=dict(g['by_variant']), positive_controls=pos,
             held_out_proof_containments=contain,
             containments_in_prompts=sum(1 for c in contain if c['where'] == 'prompt'),
             containments_in_targets=sum(1 for c in contain if c['where'] == 'target'),
             containments_in_targets_own_proof=sum(1 for c in contain if c.get('own_proof_contains_it')),
             held_out_proofs_searched=len(held_proof_by_id),
             train_ids_in_test=len({r['id'] for r in train_recs} & {o['id'] for o in test}),
             train_statements_equal_to_test=sum(norm(o['thm_stmt']) in test_stmt for o in wake),
             distinctive_held_out_proofs=guard.n_distinctive_proofs)
    atomic_write(PREP / 'guard.json', json.dumps(g, indent=1))
    print('guard:', {k: v for k, v in g.items() if k not in ('raised_items', 'held_out_proof_containments')},
          'containments', len(contain), flush=True)

    for f in ('test_curated.jsonl.gz', 'test_retrieved.jsonl.gz', 'train.jsonl.gz'):
        hashes[f] = sha((PREP / f).read_bytes())
        hashes[f + ':content'] = sha(gzip.open(PREP / f).read())
    atomic_write(PREP / 'prompt_hashes.json', json.dumps(hashes, indent=1))
    atomic_write(PREP / 'prompt_stats.json', json.dumps(stats, indent=1))

    # ---- known-answer canary jobs for the checker (exact production path: c2_check.py 'gt' and 'cand' kinds)
    jobs = []
    for o in test:
        base = {'snapshot': o['snapshot_id'], 'file': o['file'], 'prefix_len': int(o['prefix_len']),
                'statement': o['thm_stmt'], 'decl_end': int(o['decl_end']) if o.get('decl_end') else None}
        jobs.append(dict(base, job=f"gt|{o['id']}", kind='gt', proof=o['ground_truth_proof']))
    for k, o in enumerate(test[::13]):
        base = {'snapshot': o['snapshot_id'], 'file': o['file'], 'prefix_len': int(o['prefix_len']),
                'statement': o['thm_stmt'], 'decl_end': int(o['decl_end']) if o.get('decl_end') else None}
        jobs.append(dict(base, job=f"neg_sorry|{o['id']}", kind='cand', proof=':= by\n  sorry', aux=''))
        jobs.append(dict(base, job=f"neg_done|{o['id']}", kind='cand', proof=':= by\n  done', aux=''))
        jobs.append(dict(base, job=f"aux_gt|{o['id']}", kind='cand', proof=o['ground_truth_proof'],
                         aux=f'theorem c2_canary_helper_{k} : True := trivial'))
    atomic_write(PREP / 'gt_jobs.jsonl', '\n'.join(json.dumps(j, ensure_ascii=False) for j in jobs) + '\n')
    (C2 / 'done').mkdir(exist_ok=True)
    (C2 / 'done' / 'prep').write_text(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    print(f'prep done in {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()

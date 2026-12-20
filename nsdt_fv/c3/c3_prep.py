#!/usr/bin/env python3
"""C3 preparation on the pod (order t-2026-12-20-nsdt-fv-c3): training files per stage and for B6 under rule L1, the
fixed per-stage evaluation subset for C3 (U1), the hold-out guard over every training example, and the checker canary.

  python c3_prep.py [--n-per-stage 64] [--seed 0]

Reads C1's stream (~/c1/stream) and C2's prompts (~/c2/prep: test_<mode>.jsonl.gz, train.jsonl.gz, test_sets.json,
gt_jobs.jsonl), which are the prompts of Ben Goertzel's C2/C3 notebooks as built on the pod in C2. Writes ~/c3/prep:
  pool.json             wake obligations kept for training, dropped ones with their reasons (c3_lib.training_pool)
  train_b6.jsonl.gz     every kept wake obligation (B6, all wake sets at once)
  train_sNN.jsonl.gz    the kept wake obligations of stage NN (B2, B2c), stream order
  eval_sets.json        C3 evaluation subset per stage: seed, n per stage, eligible and excluded ids with reasons, ids,
                        sha256 (c3_lib.eval_eligible, eval_subset)
  test_<mode>.jsonl.gz  C2's test prompts restricted to the evaluation subset
  guard.json            LeanHoldoutGuard over every example of train_b6 (both variants), per-stage counts, positive
                        controls, exact containment search, id and statement overlaps
  gt_jobs.jsonl         C2's canary jobs restricted to the evaluation subset (ground truth must pass, sorry/done fail)
"""
import argparse
import gzip
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import c3_lib as L3  # noqa: E402

HOME = Path(os.path.expanduser('~'))
C1 = Path(os.environ.get('C1', HOME / 'c1'))
C2 = Path(os.environ.get('C2SRC', HOME / 'c2'))
C3 = Path(os.environ.get('C3', HOME / 'c3'))
MODES = ('curated', 'retrieved')


def wgz(p, lines):
    tmp = p.with_name(p.name + '.tmp')
    with gzip.open(tmp, 'wt') as f:
        f.write(''.join(l if l.endswith('\n') else l + '\n' for l in lines))
    os.replace(tmp, p)


def wjson(p, d):
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(d, indent=1))
    os.replace(tmp, p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n-per-stage', type=int, default=64)
    ap.add_argument('--seed', type=int, default=0)
    a = ap.parse_args()
    prep = C3 / 'prep'
    prep.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    obs = [json.loads(l) for l in open(C1 / 'stream' / 'obligations.jsonl')]
    for o in obs:
        o['repo'] = o['snapshot_id'].split('@')[0]
    by_id = {o['id']: o for o in obs}
    ts = json.loads((C2 / 'prep' / 'test_sets.json').read_text())
    stages = ts['stages']
    test_by_stage = ts['test_by_stage']
    wake_by_stage = {s: sorted(o['id'] for o in obs if o['snapshot_id'] == s and o['split'] == 'wake') for s in stages}
    assert sum(map(len, wake_by_stage.values())) == ts['n_wake'], 'wake count differs from C2'
    held = [x for x in obs if x['split'] in ('test', 'benchmark') and (x.get('ground_truth_proof') or '').strip()]
    train_recs = {}
    raw_lines = {}
    for line in gzip.open(C2 / 'prep' / 'train.jsonl.gz', 'rt'):
        r = json.loads(line)
        train_recs[r['id']] = r
        raw_lines[r['id']] = line
    wake = [by_id[i] for s in stages for i in wake_by_stage[s]]
    text = {o['id']: (' '.join(m['content'] for v in train_recs[o['id']]['variants'] for m in v),
                      train_recs[o['id']]['target']) for o in wake}
    keep, drop = L3.training_pool(wake, held, text)
    kept = set(keep)
    reasons = Counter(r for v in drop.values() for r in v)
    per_stage_train = {s: [i for i in wake_by_stage[s] if i in kept] for s in stages}
    wgz(prep / 'train_b6.jsonl.gz', [raw_lines[i] for i in keep])
    for t, s in enumerate(stages, 1):
        wgz(prep / f'train_s{t:02d}.jsonl.gz', [raw_lines[i] for i in per_stage_train[s]])
    wjson(prep / 'pool.json', {
        'wake_total': len(wake), 'kept': len(keep), 'dropped': len(drop), 'drop_reasons': dict(reasons),
        'dropped_ids': drop, 'kept_per_stage': {s: len(v) for s, v in per_stage_train.items()},
        'wake_per_stage': {s: len(v) for s, v in wake_by_stage.items()},
        'kept_sha256': L3.ids_sha256(keep), 'contain_min_chars': L3.CONTAIN_MIN})

    # ---- U1: evaluation eligibility and the fixed subset
    test = [by_id[i] for s in stages for i in test_by_stage[s]]
    ok, excl = L3.eval_eligible(test, [by_id[i] for i in keep])
    elig = {s: [i for i in test_by_stage[s] if i in ok] for s in stages}
    sub = L3.eval_subset(elig, a.n_per_stage, a.seed)
    ids = sorted(i for v in sub.values() for i in v)
    wjson(prep / 'eval_sets.json', {
        'stages': stages, 'seed': a.seed, 'n_per_stage': a.n_per_stage,
        'method': 'per stage: test obligations of C1 (C2 test_sets.json) minus U1 exclusions; random.Random(seed).sample '
                  'of min(n, eligible) from the sorted eligible ids, stages in stream order',
        'test_per_stage': {s: len(test_by_stage[s]) for s in stages},
        'eligible_per_stage': {s: len(v) for s, v in elig.items()},
        'excluded': excl, 'excluded_reasons': dict(Counter(r for v in excl.values() for r in v)),
        'test_by_stage': sub, 'n_eval': len(ids), 'eval_sha256': L3.ids_sha256(ids),
        'parent_test_set_sha256': ts['test_set_sha256']})
    keep_ids = set(ids)
    for mode in MODES:
        lines = [l for l in gzip.open(C2 / 'prep' / f'test_{mode}.jsonl.gz', 'rt') if json.loads(l)['id'] in keep_ids]
        assert len(lines) == len(ids), (mode, len(lines), len(ids))
        wgz(prep / f'test_{mode}.jsonl.gz', lines)
    gt = [l for l in open(C2 / 'prep' / 'gt_jobs.jsonl') if l.strip() and json.loads(l)['job'].split('|', 1)[1] in keep_ids]
    (prep / 'gt_jobs.jsonl').write_text(''.join(gt))

    # ---- rule L1: the hold-out guard over every training example (B6 file = union of the stage files)
    sys.path.insert(0, str(C2 / 'code'))
    from nsdt_fv.data.holdout import LeakError, LeanHoldoutGuard   # noqa: E402
    from nsdt_fv.data.schemas import to_internal_names             # noqa: E402
    guard = LeanHoldoutGuard([to_internal_names(o) for o in obs], dev_projects=sorted({o['repo'] for o in obs}))
    stage_of = {i: s for s in stages for i in per_stage_train[s]}
    g = {'examples': 0, 'raised': 0, 'raised_items': [], 'examples_per_stage': Counter(), 'raised_per_stage': Counter()}
    for i in keep:
        o, rec = by_id[i], train_recs[i]
        for mode, msgs in zip(MODES, rec['variants']):
            ex = {'kind': 'wake', 'statement': o['thm_stmt'], 'source': 'human', 'source_ids': [i],
                  'input': '\n'.join(m['content'] for m in msgs), 'target': rec['target']}
            g['examples'] += 1
            g['examples_per_stage'][stage_of[i]] += 1
            try:
                guard.check(ex)
            except LeakError as e:
                g['raised'] += 1
                g['raised_per_stage'][stage_of[i]] += 1
                g['raised_items'].append({'id': i, 'mode': mode, 'rule': e.rule, 'detail': str(e.detail)[:160]})
    pos = {'n': 0, 'raised': 0}
    for k, i in enumerate(keep[:200]):
        o, rec = by_id[i], train_recs[i]
        h = held[(k * 7919) % len(held)]
        ex = {'kind': 'wake', 'statement': o['thm_stmt'], 'source': 'human', 'source_ids': [i],
              'input': '\n'.join(m['content'] for m in rec['variants'][0]) + '\n' + h['thm_stmt'] + ' ' +
              h['ground_truth_proof'], 'target': rec['target']}
        pos['n'] += 1
        try:
            guard.check(ex)
        except LeakError:
            pos['raised'] += 1
    hp = {x['id']: L3.norm_ws(x['ground_truth_proof']) for x in held}
    hp = {k: v for k, v in hp.items() if len(v) >= L3.CONTAIN_MIN}
    contain = []
    for i in keep:
        pr, tg = text[i]
        pr, tg = L3.norm_ws(pr), L3.norm_ws(tg)
        for hid, p in hp.items():
            if p in pr or p in tg:
                contain.append({'train_id': i, 'held_id': hid, 'where': 'prompt' if p in pr else 'target'})
    test_ids = {o['id'] for o in test}
    bench_ids = {o['id'] for o in obs if o['split'] == 'benchmark'}
    test_body = {L3.stmt_body(o['thm_stmt']) for o in held}
    g.update(examples_per_stage=dict(g['examples_per_stage']), raised_per_stage=dict(g['raised_per_stage']),
             positive_controls=pos, held_out_proofs_searched=len(hp), held_out_proof_containments=contain,
             train_ids_in_test=len(kept & test_ids), train_ids_in_benchmark=len(kept & bench_ids),
             train_statement_bodies_equal_to_held_out=sum(L3.stmt_body(by_id[i]['thm_stmt']) in test_body for i in keep),
             eval_ids_in_any_training_stage=len(keep_ids & kept),
             eval_proofs_identical_to_a_training_proof=sum(
                 L3.norm_ws(by_id[i]['ground_truth_proof']) in {L3.norm_ws(by_id[w]['ground_truth_proof']) for w in keep}
                 for i in ids))
    wjson(prep / 'guard.json', g)
    (C3 / 'done').mkdir(exist_ok=True)
    (C3 / 'done' / 'prep').write_text(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    print(json.dumps({'kept': len(keep), 'dropped': len(drop), 'drop_reasons': dict(reasons),
                      'kept_per_stage': {s: len(v) for s, v in per_stage_train.items()},
                      'eligible_per_stage': {s: len(v) for s, v in elig.items()},
                      'eval_per_stage': {s: len(v) for s, v in sub.items()}, 'n_eval': len(ids),
                      'excluded_reasons': dict(Counter(r for v in excl.values() for r in v)),
                      'guard_raised': g['raised'], 'guard_examples': g['examples'], 'positive_controls': pos,
                      'containments': len(contain), 'seconds': round(time.time() - t0)}))


if __name__ == '__main__':
    main()

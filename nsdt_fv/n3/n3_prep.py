#!/usr/bin/env python3
"""N3 preparation on the pod (order t-2026-12-24-nsdt-fv-n3-forgetting; docs/N_PLAN.md sections 4 and 4a).

  ~/c2/venv/bin/python n3_prep.py          (writes ~/n3/prep; CPU only, no model)

N3 uses N2's items unchanged: the test prompts (curated mode), check job fields and canary of N2's prep (~/n2/prep,
committed hashes runs/N2/prep_files.sha256) and N2's training records (train_b6.jsonl.gz = train_whole + train_finer of
runs/N2/sets.json), split by stage. Writes ~/n3/prep:
  train_sNN.jsonl.gz      the training records of stage NN (train_whole then train_finer of the stage, set order)
  rows/row_tNN.jsonl.gz   the prompts evaluated after stage t (t = 0: the frozen base, every stage; t >= 1: every
                          stage j <= t + 1), in N2's seeded generation order (runs/N2/sets.json generation_order), n = 8
  items.json, gt_jobs.jsonl  links to N2's (check job fields; known-answer canary through the production checker)
  guard.json              rule L1 (N2's guard: N1's rule and the LeanHoldoutGuard, each with injected leaks, exact
                          containment, id and statement overlaps) run on every stage's training set separately;
                          'passes' only if every stage passes
  prep_files.sha256
"""
import gzip
import hashlib
import json
import os
import sys
import time
from pathlib import Path

HOME = Path(os.path.expanduser('~'))
N2, N3 = HOME / 'n2', Path(os.environ.get('N3', HOME / 'n3'))
PREP = N3 / 'prep'
sys.path.insert(0, str(HOME / 'n2' / 'bin'))
sys.path.insert(0, str(HOME / 'c3' / 'bin'))
sys.path.insert(0, str(HOME / 'n1' / 'bin'))
import n2_prep as P2  # noqa: E402

TEST_SETS = P2.TEST_SETS


def sha(b):
    return hashlib.sha256(b).hexdigest()


def main():
    t0 = time.time()
    (PREP / 'rows').mkdir(parents=True, exist_ok=True)
    sets = json.loads((N3 / 'sets.json').read_text())
    stages = sets['stages']
    T = len(stages)
    S = {k: d['ids'] for k, d in sets['sets'].items()}
    stage_no = {s: j for j, s in enumerate(stages, 1)}
    # N2's prep files are the ones N2 committed
    want = dict(l.split()[::-1] for l in open(HOME / 'n3' / 'n2_prep_files.sha256') if l.strip())
    for name in ('test_curated.jsonl.gz', 'items.json', 'gt_jobs.jsonl', 'train_b6.jsonl.gz'):
        got = sha((N2 / 'prep' / name).read_bytes())
        assert got == want[name], (name, got, want[name])
    # training records per stage
    raw = {}
    for line in gzip.open(N2 / 'prep' / 'train_b6.jsonl.gz', 'rt'):
        r = json.loads(line)
        raw[r['id']] = line if line.endswith('\n') else line + '\n'
    counts = {}
    for s in stages:
        ids = S['train_whole'][s] + S['train_finer'][s]
        P2.wgz(PREP / f'train_s{stage_no[s]:02d}.jsonl.gz', [raw[i] for i in ids])
        counts[s] = {'whole': len(S['train_whole'][s]), 'finer': len(S['train_finer'][s])}
    assert sum(c['whole'] + c['finer'] for c in counts.values()) == len(raw)
    # evaluation rows
    test = [json.loads(l) for l in gzip.open(N2 / 'prep' / 'test_curated.jsonl.gz', 'rt')]
    order = sets['generation_order']['ids']
    assert [r['id'] for r in test] == order
    rows = {}
    for t in range(0, T + 1):
        lines = []
        for r in test:
            j = stage_no[r['stage']]
            if t == 0 or j <= t + 1:
                lines.append(json.dumps(dict(r, n=8, stage_no=j), ensure_ascii=False))
        P2.wgz(PREP / 'rows' / f'row_t{t:02d}.jsonl.gz', lines)
        rows[t] = len(lines)
    for name in ('items.json', 'gt_jobs.jsonl'):
        if not (PREP / name).exists():
            os.symlink(N2 / 'prep' / name, PREP / name)
    # rule L1 on every stage's training set (N2's guard function, unchanged)
    obs = [json.loads(l) for l in open(HOME / 'c1' / 'stream' / 'obligations.jsonl')]
    for o in obs:
        o['repo'] = o['snapshot_id'].split('@')[0]
    by_id = {o['id']: o for o in obs}
    fr = P2.finer_rows()
    test_ids = [i for k in TEST_SETS for v in S[k].values() for i in v]

    def pseudo(i):
        r = fr[i]
        p = dict(by_id[r['parent']])
        p.update(id=i, thm_stmt=r['statement'], thm_name=P2.thm_name_of(r['statement']),
                 ground_truth_proof=P2.gt_proof(r), parent=r['parent'])
        return p
    g = {'stages': {}, 'train_counts': counts, 'row_prompts': rows}
    ok = True
    for s in stages:
        trecs = []
        for i in S['train_whole'][s]:
            trecs.append(('whole', by_id[i], json.loads(raw[i])))
        for i in S['train_finer'][s]:
            trecs.append(('finer', pseudo(i), json.loads(raw[i])))
        r = P2.guard(obs, by_id, fr, trecs, set(test_ids))
        g['stages'][s] = r
        ok = ok and r['passes']
        print(s, {k: v for k, v in r.items() if not isinstance(v, (list, dict))}, f'{time.time() - t0:.0f}s', flush=True)
    g['passes'] = ok
    P2.wjson(PREP / 'guard.json', g)
    files = sorted(p for p in PREP.rglob('*') if p.is_file() and p.name != 'prep_files.sha256')
    (PREP / 'prep_files.sha256').write_text(''.join(f'{sha(p.read_bytes())}  {p.relative_to(PREP)}\n' for p in files))
    (N3 / 'done').mkdir(exist_ok=True)
    (N3 / 'done' / 'prep').write_text(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    print(json.dumps({'rows': rows, 'counts': counts, 'guard_passes': ok, 'seconds': round(time.time() - t0)}))


if __name__ == '__main__':
    main()

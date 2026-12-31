#!/usr/bin/env python3
"""D1run: step 0 numbers per stage, from the committed gens and check rows, with run_step0's own functions (same cell rule,
same 'solved', same bootstrap). Offline, CPU only. Writes <root>/report_per_stage.json.
Intervals 'by module' are run_step0.interval as in the report; 'by theorem' is the same bootstrap with each item its own cluster.
(The pod copy, scripts/pod/step0_perstage.py, is the same code with the pod's path.)
  python3 nsdt_fv/runs/D1run/scripts/step0_per_stage.py --root <step0 dir>      (from the repository root)"""
import argparse, json, sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(REPO / 'nsdt_fv' / 'n2'))
from nsdt_fv.d1 import run_step0 as S  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument('--root', required=True); a = ap.parse_args()
cfg = S.Q.load_config(); c, root = cfg['step0'], Path(a.root)
ids, stages = S.items_of(c['stages'])
module = {m['id']: m['module'] for m in S.V.load_manifest()}
rows = {r['job']: r for r in map(json.loads, open(root / 'check' / 'rows.jsonl'))}
cell, missing, samples = {}, 0, {}
for u in S.units(root):
    _, sj, s, arm = u.split('.')
    for (i, _), r in S.Q.read_samples(root / 'gens' / u).items():
        k = (int(sj[5:]), i, int(s[1:]), arm)
        row = rows.get(f"{i}|{S.L2.cand_hash(r['cand'])}") if r['cand'] else None
        missing += bool(r['cand']) and row is None
        cell[k] = cell.get(k, False) or bool(row and S.solved(row))
        samples[(int(sj[5:]), arm)] = samples.get((int(sj[5:]), arm), 0) + 1
seeds, arms = c['training_seeds'], c['arms']
have = sorted({(j, i) for j, i, _, _ in cell if all((j, i, s, x) in cell for s in seeds for x in arms)})
mean = lambda j, i, arm: sum(cell[(j, i, s, arm)] for s in seeds) / len(seeds)  # noqa: E731
out = dict(unchecked_candidates=missing, items_complete=len(have), pooled={}, stages={})
excl = c['exclude_check']
for lab, keep in (('all', have), ('without ' + ','.join(excl), [(j, i) for j, i in have if stages[j - 1] not in excl])):
    for name, x, y in (('H-P', 'H', 'P'), ('H_curated-P', 'H_curated', 'P'), ('H_curated-H', 'H_curated', 'H')):
        d = [mean(j, i, x) - mean(j, i, y) for j, i in keep]
        out['pooled'][f'{name} {lab}'] = dict(
            by_module=S.interval(d, [j for j, _ in keep], [module[i] for _, i in keep], c['bootstrap_draws'], c['bootstrap_seed']),
            by_theorem=S.interval(d, [j for j, _ in keep], [i for _, i in keep], c['bootstrap_draws'], c['bootstrap_seed']))
for j in sorted(ids):
    keep = [(jj, i) for jj, i in have if jj == j]
    st = dict(snapshot=stages[j - 1], items_planned=len(ids[j]), items_complete=len(keep),
              samples={x: samples.get((j, x), 0) for x in arms})
    if keep:
        st['solved_percent'] = {x: 100 * sum(mean(jj, i, x) for jj, i in keep) / len(keep) for x in arms}
        for name, x, y in (('H-P', 'H', 'P'), ('H_curated-P', 'H_curated', 'P'), ('H_curated-H', 'H_curated', 'H')):
            d = [mean(jj, i, x) - mean(jj, i, y) for jj, i in keep]
            st[name] = S.interval(d, [jj for jj, _ in keep], [module[i] for _, i in keep], c['bootstrap_draws'], c['bootstrap_seed'])
            st[name + ' by theorem'] = S.interval(d, [jj for jj, _ in keep], [i for _, i in keep], c['bootstrap_draws'],
                                                  c['bootstrap_seed'])
    out['stages'][str(j)] = st
S.Q.write_json(root / 'report_per_stage.json', out)
print(json.dumps(out, indent=1))

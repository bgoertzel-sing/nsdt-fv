#!/usr/bin/env python3
"""N2 (A5): what N2's measurements mean for N3's sizes. Re-runs N1's F simulation (nsdt_fv/n1/n1_sizes.py, its model
fitted to C3 exactly as N1 did, seed 20261223) for the two N3 designs of docs/N_PLAN.md section 4, with two changes
taken from N2's measurements (runs/N2/report.json):
  1. clustering: a parent's whole test obligation and its finer items form ONE cluster (N1's design treated whole
     items and finer items as separate clusters; in fact every finer test item's parent is a test_whole item);
  2. rho: the measured intra-proof correlation (one-way ICC of the better frozen arm's pass@8 over parents with at
     least two items) next to N1's 0 and 0.6.
  python3 nsdt_fv/n2/n2_n3sizes.py [--reps 1000]  -> runs/N2/n3_sizes.json
"""
import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / 'runs'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', type=int, default=20261223)
    ap.add_argument('--reps', type=int, default=1000)
    a = ap.parse_args()
    spec = importlib.util.spec_from_file_location('n1_sizes', HERE.parent / 'n1' / 'n1_sizes.py')
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    rep = json.loads((RUNS / 'N2' / 'report.json').read_text())
    icc = rep['a5']['icc_frozen']['icc']
    rng = np.random.default_rng(a.seed)
    d = S.load_c3()
    stages = d['stages']
    tg = S.f_targets(d)
    fm = S.fit_f_model(tg, rng)
    c3p = [s['pass4'] for s in tg['per_stage']]
    sets = json.loads((RUNS / 'N2' / 'sets.json').read_text())['sets']
    cl = []
    for s in stages:
        fin = {}
        for i in sets['test_finer']['ids'][s]:
            fin[i.split('#')[0]] = fin.get(i.split('#')[0], 0) + 1
        cl.append(np.array([1 + fin.get(p, 0) for p in sets['test_whole']['ids'][s]], dtype=int))
    med = float(np.median(c3p))
    designs = {'T8_joined': {'stage_p4': c3p, 'clusters': cl},
               'T10_leanmlir_joined': {'stage_p4': c3p[:3] + [med] + c3p[3:] + [med],
                                       'clusters': cl[:3] + [np.ones(150, dtype=int)] + cl[3:] + [np.ones(150, dtype=int)]}}
    out = {'seed': a.seed, 'reps': a.reps, 'f_model': fm, 'rho_measured': icc,
           'designs': {k: {'items_per_stage': [int(c.sum()) for c in v['clusters']],
                           'clusters_per_stage': [len(c) for c in v['clusters']]} for k, v in designs.items()},
           'grid': []}
    rhos = sorted({0.0, 0.6, round(max(0.0, min(0.95, icc or 0.0)), 3)})
    for name, ds in designs.items():
        for rho in rhos:
            for D in (0.0, 0.025, 0.05, 0.075):
                e = S.f_sim(rng, ds, fm['sigma'], fm['tau'], D, rho, a.reps, 8)
                out['grid'].append({'design': name, 'k': 8, 'rho': rho, 'D': D,
                                    **{est: S.summarize(v, D) for est, v in e.items()}})
    (RUNS / 'N2' / 'n3_sizes.json').write_text(json.dumps(out, indent=1))
    for r in out['grid']:
        cf = r.get('crossfit') or r.get('cross_fitted') or {}
        print(r['design'], r['rho'], r['D'], {k: v for k, v in cf.items()} if isinstance(cf, dict) else cf)


if __name__ == '__main__':
    main()

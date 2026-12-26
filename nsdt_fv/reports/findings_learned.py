#!/usr/bin/env python3
"""How much was learned on the N3 stream, in the same measure as its forgetting F.

  python3 nsdt_fv/reports/findings_learned.py   -> nsdt_fv/reports/findings_learned.json

Reads only committed files (runs/N3/outcomes.jsonl.gz, runs/N2/sets.json, runs/N3/report.json). No new experiment.
Measure: unbiased pass@4 on the gate items, mean over stages 1..7 with equal weight (as N3's F), mean of two seeds.
Interval: N3's bootstrap (parent proofs within stages, 10,000, same generator, seed and draw order).
Known-answer check: own - end must equal N3's published 'own' estimate and intervals, else nothing is written.
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'n3'))
import n3_report as R  # noqa: E402

LEVELS = ('base', 'before', 'own', 'end')
CONTRASTS = {'own_minus_base': ('own', 'base'), 'own_minus_before': ('own', 'before'),
             'end_minus_base': ('end', 'base'), 'own_minus_end': ('own', 'end')}


def ci(x):
    x = np.sort(x)
    return [float(x[int(0.025 * len(x))]), float(x[int(0.975 * len(x)) - 1])]


def main():
    stages, info, cells, _ = R.load(ROOT / 'runs/N3')
    seeds = (1, 2)
    data = {}
    for j in range(1, R.T):
        gate = sorted(i for i, v in info.items() if v['stage'] == j and v['set'] in R.GATE_SETS)
        triv = sorted(i for i, v in info.items() if v['stage'] == j and v['set'] not in R.GATE_SETS)
        ids = gate + triv
        par = sorted({info[i]['parent'] for i in ids})
        pos = {p: n for n, p in enumerate(par)}

        def row(s, t):
            return [1 - R.COMB[sum(1 for k, (ok, _) in cells.get((R.unit(s, t), i), {}).items() if k < 8 and ok)]
                    for i in ids]
        U = np.array([[row(s, t) for t in (0, j - 1, j, R.T)] for s in seeds])          # (seed, level, item)
        data[j] = (U, np.array([1.0] * len(gate) + [0.0] * len(triv)), np.array([pos[info[i]['parent']] for i in ids]),
                   len(par))

    def levels(weights):
        """(B, stage, seed, level) stage rates."""
        out = []
        for j, (U, m, pidx, _) in data.items():
            W = weights[j][:, pidx] * m
            out.append(np.einsum('bn,sln->bsl', W, U) / np.maximum(W.sum(1), 1e-12)[:, None, None])
        return np.stack(out, 1)

    point = levels({j: np.ones((1, d[3])) for j, d in data.items()})
    rng = np.random.default_rng(R.BSEED)
    boots = []
    for _ in range(0, R.BOOT, 250):
        boots.append(levels({j: rng.multinomial(d[3], np.full(d[3], 1 / d[3]), size=250).astype(float)
                             for j, d in data.items()}))
    boots = np.concatenate(boots)

    def summarise(sel):
        res = {}
        p, b = point[:, sel].mean(1), boots[:, sel].mean(1)                              # (B, seed, level)
        idx = {n: k for k, n in enumerate(LEVELS)}
        items = {n: (p[..., idx[n]], b[..., idx[n]]) for n in LEVELS}
        items.update({n: (p[..., idx[x]] - p[..., idx[y]], b[..., idx[x]] - b[..., idx[y]])
                      for n, (x, y) in CONTRASTS.items()})
        for n, (pp, bb) in items.items():
            res[n] = {str(s): {'point': float(pp[0, k]), 'ci95': ci(bb[:, k])} for k, s in enumerate(seeds)}
            res[n]['mean'] = {'point': float(pp[0].mean()), 'ci95': ci(bb.mean(1))}
        return res

    out = {'measure': 'unbiased pass@4, gate items, equal stage weights, mean of two seeds',
           'stages_1_to_7': summarise(list(range(7))),
           'stages_1_to_6_without_structural_zero': summarise(list(range(6))),
           'per_stage_mean_of_seeds': {stages[j - 1]: dict(zip(LEVELS, point[0, j - 1].mean(0).tolist()))
                                       for j in data}}
    want = json.loads((ROOT / 'runs/N3/report.json').read_text())['estimates']['gate']['own']
    got = out['stages_1_to_7']['own_minus_end']
    for k in ('1', '2', 'mean'):
        a = [want[k]['point'], *want[k]['ci95']]
        b = [got[k]['point'], *got[k]['ci95']]
        if not np.allclose(a, b, atol=1e-9):
            sys.exit(f'known-answer check failed for {k}: N3 {a}, here {b}')
    print("known-answer check: N3's own-stage difference and intervals reproduced")
    (ROOT / 'reports/findings_learned.json').write_text(json.dumps(out, indent=1) + '\n')
    for g in ('stages_1_to_7', 'stages_1_to_6_without_structural_zero'):
        for n, e in out[g].items():
            print(g, n, ' | '.join(f"{k} {100*v['point']:+.2f} [{100*v['ci95'][0]:+.2f}, {100*v['ci95'][1]:+.2f}]"
                                   for k, v in e.items()))
    for s, e in out['per_stage_mean_of_seeds'].items():
        print(s, {k: round(100 * v, 1) for k, v in e.items()})


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""N3 report (order t-2026-12-24-nsdt-fv-n3-forgetting; docs/N_PLAN.md sections 4 and 4a). Recomputes every number from
the committed per-sample outcomes:

  python3 nsdt_fv/n3/n3_report.py      -> nsdt_fv/runs/N3/report.json and report_tables.md

Inputs: runs/N3/outcomes.jsonl.gz (n3_units.py outcomes; one line per sample), runs/N3/canary.json, runs/N2/sets.json
(items, stages, parents), runs/N3/sim/sim.json (simulated null bias of the plug-in F).
Solved (N_PLAN 2a amendment 5): the checker's row says 'pass', no sorry, and the theorem's axioms are among propext,
Classical.choice, Quot.sound. A sample without a candidate, or whose candidate was never checked, is a failure; cells
with fewer than 8 samples are listed (missing samples count as failures).
Rows: t = 0 frozen base (shared by both seeds), t = 1..8 after training stage t. Cells: row t on stage j <= t + 1.
Gate estimator (section 4a): parent-cross-fitted F on the gate items (test_whole + test_finer, non-trivial) per training
seed; gate on the mean of the two seeds; interval: bootstrap over parent proofs within stages (the same draw for both
seeds and every row), 10,000 resamples, seed 20261224, percentile 95%.
"""
import gzip
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs' / 'N3'
S = 'qwen3-1.7b'
T = 8
SEEDS = (1, 2)
STD = {'propext', 'Classical.choice', 'Quot.sound'}
BOOT, BSEED = 10000, 20261224
M_SPLITS = 32
THRESH = 0.05
GATE_SETS = ('test_whole', 'test_finer')
COMB = np.array([math.comb(8 - c, 4) / math.comb(8, 4) for c in range(9)])


def unit(seed, t):
    return f'{S}__base__s00' if t == 0 else f'{S}__B2-seed{seed}__s{t:02d}'


def load():
    sets = json.loads((ROOT / 'runs/N2/sets.json').read_text())
    stages = sets['stages']
    info = {}
    for k, d in sets['sets'].items():
        if not k.startswith('test'):
            continue
        for j, s in enumerate(stages, 1):
            for i in d['ids'][s]:
                info[i] = {'set': k, 'stage': j, 'parent': i.split('#')[0], 'kind': 'finer' if '#' in i else 'whole'}
    cells = defaultdict(dict)        # (unit, id) -> {k: (solved, cand)}
    drops = Counter()
    for line in gzip.open(RUN / 'outcomes.jsonl.gz', 'rt'):
        r = json.loads(line)
        ok = r.get('result') == 'pass' and not r.get('sorry')
        solved = ok and r.get('axioms') is not None and set(r['axioms']) <= STD
        if ok and not solved:
            drops[r['unit']] += 1
        cells[(r['unit'], r['id'])][int(r['k'])] = (solved, r.get('cand'))
    return stages, info, cells, drops


def fold_masks(ids_by_stage, info):
    """M fixed half-splits of the parents of each stage (random.Random over the sorted parent ids)."""
    out = {}
    for j, ids in ids_by_stage.items():
        ps = sorted({info[i]['parent'] for i in ids})
        ms = []
        for m in range(M_SPLITS):
            rng = random.Random(f'{BSEED}:{j}:{m}')
            sh = ps[:]
            rng.shuffle(sh)
            A = set(sh[: len(sh) // 2])
            ms.append([info[i]['parent'] in A for i in ids])
        out[j] = np.array(ms, dtype=float)          # (M, N_j)
    return out


def main():
    stages, info, cells, drops = load()
    gate_ids = {j: sorted(i for i, v in info.items() if v['stage'] == j and v['set'] in GATE_SETS) for j in range(1, T + 1)}
    triv_ids = {j: sorted(i for i, v in info.items() if v['stage'] == j and v['set'] not in GATE_SETS) for j in range(1, T + 1)}
    canary = json.loads((RUN / 'canary.json').read_text())
    gt_fail = {b['job'].split('|', 1)[1] for b in canary.get('gt_not_solved_by_rule', [])}
    # successes per cell, missing cells
    K = {}                     # (seed, t, id) -> successes among 8 (row 0 shared)
    D = {}                     # (seed, t, id) -> distinct candidates
    missing = []
    for seed in SEEDS:
        for t in range(0, T + 1):
            u = unit(seed, t)
            for j in range(1, T + 1):
                if t > 0 and j > t + 1:
                    continue
                for i in gate_ids[j] + triv_ids[j]:
                    c = cells.get((u, i), {})
                    if len(c) < 8 and (seed == 1 or t > 0):
                        missing.append({'unit': u, 'id': i, 'samples': len(c)})
                    K[(seed, t, i)] = sum(1 for k, (s, _) in c.items() if k < 8 and s)
                    D[(seed, t, i)] = len({cd for _, (s, cd) in c.items()}) if c else 0
                    K[(seed, t, i, 'h1')] = sum(1 for k, (s, _) in c.items() if k < 4 and s)
                    K[(seed, t, i, 'h2')] = sum(1 for k, (s, _) in c.items() if 4 <= k < 8 and s)
    folds = fold_masks(gate_ids, info)

    def est(seed, ids_by_stage, weights=None, fold=None):
        """Point estimates for one seed on the given items: dict of E1 plug-in, E2 sample-cross, E3 parent-cross,
        E3 item-weighted, own-stage difference, per-stage E3. weights: {id: multiplicity} (bootstrap)."""
        res = {'E1': [], 'E2': [], 'E3': [], 'n': [], 'own': [], 'per_stage': {}}
        for j in range(1, T):
            ids = ids_by_stage[j]
            if not ids:
                continue
            w = np.array([weights.get(i, 0) if weights is not None else 1 for i in ids], dtype=float)
            if w.sum() == 0:
                continue
            rows = list(range(j, T))
            U = np.array([[1 - COMB[K[(seed, t, i)]] for i in ids] for t in range(j, T + 1)])         # rows j..T
            h1 = np.array([[K[(seed, t, i, 'h1')] > 0 for i in ids] for t in range(j, T + 1)], dtype=float)
            h2 = np.array([[K[(seed, t, i, 'h2')] > 0 for i in ids] for t in range(j, T + 1)], dtype=float)
            a1 = h1 @ w / w.sum()
            a2 = h2 @ w / w.sum()
            res['E1'].append(a1[:-1].max() - a1[-1])
            res['E2'].append(a2[int(a1[:-1].argmax())] - a2[-1])
            fm = (fold if fold is not None else folds)[j]
            if fm.shape[1] != len(ids):
                fm = np.array([[f for f, i in zip(row, gate_ids[j]) if i in set(ids)] for row in fm])
            fa = fm * w
            fb = (1 - fm) * w
            na, nb = fa.sum(1), fb.sum(1)
            sa = (fa @ U.T) / np.maximum(na, 1e-9)[:, None]        # (M, rows j..T)
            sb = (fb @ U.T) / np.maximum(nb, 1e-9)[:, None]
            ta = sa[:, :-1].argmax(1)
            tb = sb[:, :-1].argmax(1)
            M = np.arange(len(na))
            dB = sb[M, ta] - sb[:, -1]
            dA = sa[M, tb] - sa[:, -1]
            ok = (na > 0) & (nb > 0)
            Fj = float(((nb * dB + na * dA) / (na + nb))[ok].mean()) if ok.any() else float('nan')
            res['E3'].append(Fj)
            res['n'].append(w.sum())
            res['own'].append(float(U[0] @ w / w.sum() - U[-1] @ w / w.sum()))
            res['per_stage'][j] = Fj
        out = {k: float(np.mean(res[k])) for k in ('E1', 'E2', 'E3', 'own')}
        out['E3_item_weighted'] = float(np.average(res['E3'], weights=res['n']))
        out['per_stage'] = res['per_stage']
        return out

    def subset(pred):
        return {j: [i for i in gate_ids[j] if pred(i)] for j in gate_ids}

    variants = {'gate': gate_ids,
                'whole_only': subset(lambda i: info[i]['kind'] == 'whole'),
                'finer_only': subset(lambda i: info[i]['kind'] == 'finer'),
                'without_gt_strict_fail': subset(lambda i: i not in gt_fail),
                'trivial_strata': triv_ids}
    point = {v: {s: est(s, ids) for s in SEEDS} for v, ids in variants.items()}
    # bootstrap over parents within stages, the same draw for both seeds and every variant
    rng = random.Random(BSEED)
    parents_by_stage = {j: sorted({info[i]['parent'] for i in gate_ids[j] + triv_ids[j]}) for j in gate_ids}
    boots = {v: {s: [] for s in list(SEEDS) + ['mean']} for v in variants}
    bkeys = ('E3', 'E1', 'E2', 'E3_item_weighted', 'own')
    bstore = {v: {k: {s: [] for s in list(SEEDS) + ['mean']} for k in bkeys} for v in variants}
    for b in range(BOOT):
        wpar = Counter()
        for j, ps in parents_by_stage.items():
            for _ in ps:
                wpar[rng.choice(ps)] += 1
        wts = {i: wpar.get(info[i]['parent'], 0) for i in info}
        for v, ids in variants.items():
            e = {s: est(s, ids, wts) for s in SEEDS}
            for k in bkeys:
                for s in SEEDS:
                    bstore[v][k][s].append(e[s][k])
                bstore[v][k]['mean'].append((e[1][k] + e[2][k]) / 2)

    def ci(xs):
        xs = sorted(x for x in xs if x == x)
        return [xs[int(0.025 * len(xs))], xs[int(0.975 * len(xs)) - 1]] if xs else [None, None]

    summary = {}
    for v in variants:
        summary[v] = {}
        for k in bkeys:
            pts = {s: point[v][s][k] for s in SEEDS}
            pts['mean'] = (pts[1] + pts[2]) / 2
            summary[v][k] = {str(s): {'point': pts[s], 'ci95': ci(bstore[v][k][s])} for s in list(SEEDS) + ['mean']}
        summary[v]['per_stage_E3'] = {str(s): {stages[j - 1]: f for j, f in point[v][s]['per_stage'].items()} for s in SEEDS}
    g = summary['gate']['E3']
    f1, f2, fm = g['1']['point'], g['2']['point'], g['mean']['point']
    if (f1 >= THRESH) != (f2 >= THRESH):
        decision = 'mixed'
    else:
        decision = 'pass' if fm >= THRESH else 'fail'
    lo, hi = g['mean']['ci95']
    gate = {'F_seed1': f1, 'F_seed2': f2, 'F_mean': fm, 'ci95_seed1': g['1']['ci95'], 'ci95_seed2': g['2']['ci95'],
            'ci95_mean': [lo, hi], 'decision': decision, 'threshold': THRESH,
            'mean_ci_excludes_5': bool(hi < THRESH or lo > THRESH), 'mean_ci_excludes_0': bool(lo > 0 or hi < 0)}
    # accuracy matrices (pass@8 and unbiased pass@4) on gate items; one-distinct share per row
    mats = {}
    for s in SEEDS:
        m8, m4, one = {}, {}, {}
        for t in range(0, T + 1):
            for j in range(1, T + 1):
                if t > 0 and j > t + 1:
                    continue
                ids = gate_ids[j]
                m8.setdefault(t, {})[j] = float(np.mean([K[(s, t, i)] > 0 for i in ids]))
                m4.setdefault(t, {})[j] = float(np.mean([1 - COMB[K[(s, t, i)]] for i in ids]))
            ids = [i for j in range(1, T + 1) if t == 0 or j <= t + 1 for i in gate_ids[j] + triv_ids[j]]
            one[t] = {'items': len(ids), 'one_distinct': sum(1 for i in ids if D[(s, t, i)] == 1),
                      'share': sum(1 for i in ids if D[(s, t, i)] == 1) / len(ids)}
        js = range(1, T + 1)
        LA = float(np.mean([m8[j][j] for j in js]))
        FWD = float(np.mean([m8[j - 1][j] for j in js]))
        ACC = float(np.mean([m4[T][j] for j in js]))
        BWT = float(np.mean([m4[T][j] - m4[j][j] for j in range(1, T)]))
        mats[str(s)] = {'pass@8': {str(t): {str(j): v for j, v in r.items()} for t, r in m8.items()},
                        'pass@4_unbiased': {str(t): {str(j): v for j, v in r.items()} for t, r in m4.items()},
                        'one_distinct_per_row': {str(t): v for t, v in one.items()},
                        'LA_pass8': LA, 'FWD_pass8': FWD, 'ACC_pass4': ACC, 'BWT_pass4': BWT}
    sim = json.loads((RUN / 'sim' / 'sim.json').read_text())
    null_bias = {f"{o['scenario']}|rho {o['rho']}|rate x{o['rate_mult']}": o['E1']['bias'] for o in sim['scenarios']
                 if o['true_F'] == 0}
    rep = {'experiment': 'N3', 'order': 't-2026-12-24-nsdt-fv-n3-forgetting', 'gate': gate, 'estimates': summary,
           'matrices': mats, 'plugin_null_bias_points_sim': null_bias, 'missing_cells': missing,
           'missing_cells_count': len(missing), 'passes_dropped_by_axiom_rule': dict(drops),
           'gt_fail_strict_rule_items': sorted(gt_fail), 'bootstrap': {'n': BOOT, 'seed': BSEED, 'unit': 'parent proof within stage'},
           'items': {v: sum(len(x) for x in ids.values()) for v, ids in variants.items()}}
    (RUN / 'report.json').write_text(json.dumps(rep, indent=1))
    f = lambda x: '-' if x is None else f'{100 * x:+.1f}'
    L = ['# N3 tables (generated by n3_report.py)', '',
         f"Gate (parent-cross-fitted F, mean of two seeds): {f(fm)} points, 95% CI [{f(lo)}, {f(hi)}]; seed 1 {f(f1)} "
         f"{[f(x) for x in g['1']['ci95']]}, seed 2 {f(f2)} {[f(x) for x in g['2']['ci95']]}; decision: {decision}.", '',
         '| items | estimator | seed 1 | seed 2 | mean [95% CI] |', '|---|---|---|---|---|']
    for v in variants:
        for k in bkeys:
            e = summary[v][k]
            L.append(f"| {v} | {k} | {f(e['1']['point'])} | {f(e['2']['point'])} | {f(e['mean']['point'])} [{f(e['mean']['ci95'][0])}, {f(e['mean']['ci95'][1])}] |")
    L += ['', '## F per stage (E3, gate items)', '', '| stage | seed 1 | seed 2 |', '|---|---|---|']
    for j in range(1, T):
        L.append(f"| {j} {stages[j - 1]} | {f(point['gate'][1]['per_stage'].get(j))} | {f(point['gate'][2]['per_stage'].get(j))} |")
    for s in SEEDS:
        for name in ('pass@8', 'pass@4_unbiased'):
            L += ['', f'## Seed {s}, accuracy matrix a(t, j), {name}, gate items (rows t, columns j)', '',
                  '| t \\ j | ' + ' | '.join(str(j) for j in range(1, T + 1)) + ' | one distinct candidate (all items of the row) |',
                  '|' + '---|' * (T + 2)]
            for t in range(0, T + 1):
                r = mats[str(s)][name][str(t)]
                o = mats[str(s)]['one_distinct_per_row'][str(t)]
                L.append(f'| {t} | ' + ' | '.join(f"{100 * r[str(j)]:.1f}" if str(j) in r else '' for j in range(1, T + 1))
                         + f" | {o['one_distinct']}/{o['items']} ({100 * o['share']:.0f}%) |")
        m = mats[str(s)]
        L.append(f"\nLA {100 * m['LA_pass8']:.1f}, FWD {100 * m['FWD_pass8']:.1f} (pass@8); ACC {100 * m['ACC_pass4']:.1f}, BWT {100 * m['BWT_pass4']:+.1f} (pass@4)")
    L += ['', f"Missing cells: {len(missing)}", f"Passes dropped by the axiom rule: {dict(drops)}",
          f"Plug-in F null bias (sim, points): {null_bias}"]
    (RUN / 'report_tables.md').write_text('\n'.join(L) + '\n')
    print(json.dumps(gate, indent=1))


if __name__ == '__main__':
    main()

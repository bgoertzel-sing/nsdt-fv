#!/usr/bin/env python3
"""N3 report (order t-2026-12-24-nsdt-fv-n3-forgetting; docs/N_PLAN.md sections 4 and 4a). Recomputes every number from
the committed per-sample outcomes:

  python3 nsdt_fv/n3/n3_report.py                 -> nsdt_fv/runs/N3/report.json and report_tables.md
  python3 nsdt_fv/n3/n3_report.py --seeds 1 --out DIR   (one seed only, e.g. the interim after seed 1; no decision)

Inputs: runs/N3/outcomes.jsonl.gz (n3_units.py outcomes; one line per sample), runs/N3/canary.json, runs/N2/sets.json
(items, stages, parents), runs/N3/sim/sim.json (simulated null bias of the plug-in F).
Solved (N_PLAN 2a amendment 5): the checker's row says 'pass', no sorry, and the theorem's axioms are among propext,
Classical.choice, Quot.sound. A sample without a candidate, or whose candidate was never checked, is a failure; cells
with fewer than 8 samples are listed (missing samples count as failures).
Rows: t = 0 frozen base (shared by both seeds), t = 1..8 after training stage t. Cells: row t on stage j <= t + 1.
Estimators (section 4a): E3 parent-cross-fitted F (the gate), E1 plug-in, E2 sample-cross-fitted, E3 item-weighted,
own-stage difference; per training seed and their mean. Interval: bootstrap over parent proofs within stages (the same
draw for both seeds, every row and every breakdown), 10,000 resamples, numpy default_rng(20261224), percentile 95%.
"""
import argparse
import gzip
import json
import math
import random
import warnings
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
S = 'qwen3-1.7b'
T = 8
STD = {'propext', 'Classical.choice', 'Quot.sound'}
BOOT, BSEED = 10000, 20261224
M_SPLITS = 32
THRESH = 0.05
GATE_SETS = ('test_whole', 'test_finer')
COMB = np.array([math.comb(8 - c, 4) / math.comb(8, 4) for c in range(9)])
KEYS = ('E3', 'E1', 'E2', 'E3_item_weighted', 'own')
warnings.filterwarnings('ignore', category=RuntimeWarning)     # nan means of stages without items of a breakdown


def unit(seed, t):
    return f'{S}__base__s00' if t == 0 else f'{S}__B2-seed{seed}__s{t:02d}'


def fold_masks(ids_by_stage, info, tag=''):
    """M fixed half-splits of the parents of each stage (random.Random over the sorted parent ids): {j: (M, N_j)}."""
    out = {}
    for j, ids in ids_by_stage.items():
        ps = sorted({info[i]['parent'] for i in ids})
        ms = []
        for m in range(M_SPLITS):
            rng = random.Random(f'{BSEED}:{j}:{m}{tag}')
            sh = ps[:]
            rng.shuffle(sh)
            A = set(sh[: len(sh) // 2])
            ms.append([info[i]['parent'] in A for i in ids])
        out[j] = np.array(ms, dtype=float).reshape(M_SPLITS, len(ids))
    return out


def load(run):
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
    for line in gzip.open(run / 'outcomes.jsonl.gz', 'rt'):
        r = json.loads(line)
        ok = r.get('result') == 'pass' and not r.get('sorry')
        solved = ok and r.get('axioms') is not None and set(r['axioms']) <= STD
        if ok and not solved:
            drops[r['unit']] += 1
        cells[(r['unit'], r['id'])][int(r['k'])] = (solved, r.get('cand'))
    return stages, info, cells, drops


def stage_estimates(U, H1, H2, W, fa):
    """One stage j < T. U, H1, H2: (rows j..T, N) item values; W: (B, N) item weights (0 = not in the variant or not
    drawn); fa: (M, N) half-A masks. Returns dict of (B,) arrays: E1, E2, E3, own, n (weight sum)."""
    n = W.sum(1)
    safe = np.maximum(n, 1e-12)[:, None]
    a1 = W @ H1.T / safe
    a2 = W @ H2.T / safe
    au = W @ U.T / safe
    B = W.shape[0]
    E1 = a1[:, :-1].max(1) - a1[:, -1]
    E2 = a2[np.arange(B), a1[:, :-1].argmax(1)] - a2[:, -1]
    own = au[:, 0] - au[:, -1]
    WA = W[:, None, :] * fa[None]                        # (B, M, N)
    WB = W[:, None, :] * (1 - fa)[None]
    na, nb = WA.sum(2), WB.sum(2)
    sa = WA @ U.T / np.maximum(na, 1e-12)[..., None]     # (B, M, rows)
    sb = WB @ U.T / np.maximum(nb, 1e-12)[..., None]
    ta = sa[..., :-1].argmax(2)
    tb = sb[..., :-1].argmax(2)
    dB = np.take_along_axis(sb, ta[..., None], 2)[..., 0] - sb[..., -1]
    dA = np.take_along_axis(sa, tb[..., None], 2)[..., 0] - sa[..., -1]
    ok = (na > 0) & (nb > 0)
    Fj = np.where(ok, (nb * dB + na * dA) / np.maximum(na + nb, 1e-12), np.nan)
    E3 = np.nanmean(np.where(ok, Fj, np.nan), 1) if ok.any() else np.full(B, np.nan)
    valid = n > 0
    return {'E1': np.where(valid, E1, np.nan), 'E2': np.where(valid, E2, np.nan), 'E3': np.where(valid, E3, np.nan),
            'own': np.where(valid, own, np.nan), 'n': n}


def combine(per_stage):
    """per_stage: list of dicts (stages 1..T-1) -> dict of (B,) arrays: stage means (and E3 item-weighted)."""
    out = {}
    for k in ('E1', 'E2', 'E3', 'own'):
        out[k] = np.nanmean(np.stack([d[k] for d in per_stage]), 0)
    e3 = np.stack([d['E3'] for d in per_stage])
    n = np.stack([d['n'] for d in per_stage])
    w = np.where(np.isnan(e3), 0, n)
    out['E3_item_weighted'] = np.nansum(np.nan_to_num(e3) * w, 0) / np.maximum(w.sum(0), 1e-12)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', default='1,2')
    ap.add_argument('--run', default=str(ROOT / 'runs' / 'N3'))
    ap.add_argument('--out', default=None)
    ap.add_argument('--boot', type=int, default=BOOT)
    a = ap.parse_args()
    seeds = [int(x) for x in a.seeds.split(',')]
    run = Path(a.run)
    out = Path(a.out) if a.out else run
    out.mkdir(parents=True, exist_ok=True)
    stages, info, cells, drops = load(run)
    gate_ids = {j: sorted(i for i, v in info.items() if v['stage'] == j and v['set'] in GATE_SETS) for j in range(1, T + 1)}
    triv_ids = {j: sorted(i for i, v in info.items() if v['stage'] == j and v['set'] not in GATE_SETS) for j in range(1, T + 1)}
    all_ids = {j: gate_ids[j] + triv_ids[j] for j in gate_ids}
    canary = json.loads((run / 'canary.json').read_text()) if (run / 'canary.json').exists() else {}
    gt_fail = {b['job'].split('|', 1)[1] for b in canary.get('gt_not_solved_by_rule', [])}
    # successes per cell, distinct candidates, missing cells
    K, H1, H2, D = {}, {}, {}, {}
    missing = []
    for seed in seeds:
        for t in range(0, T + 1):
            u = unit(seed, t)
            for j in range(1, T + 1):
                if t > 0 and j > t + 1:
                    continue
                for i in all_ids[j]:
                    c = cells.get((u, i), {})
                    if len(c) < 8 and (seed == seeds[0] or t > 0):
                        missing.append({'unit': u, 'id': i, 'samples': len(c)})
                    K[(seed, t, i)] = sum(1 for k, (s, _) in c.items() if k < 8 and s)
                    H1[(seed, t, i)] = any(s for k, (s, _) in c.items() if k < 4)
                    H2[(seed, t, i)] = any(s for k, (s, _) in c.items() if 4 <= k < 8)
                    D[(seed, t, i)] = len({cd for _, (_, cd) in c.items()}) if c else 0
    miss_items = {m['id'] for m in missing}
    # fixed splits: the gate parents' splits are the amendment's; parents only in the trivial strata get their own
    fg = fold_masks(gate_ids, info)
    ft = fold_masks(triv_ids, info, tag=':trivial')
    fold_of = {}
    for j in gate_ids:
        for col, i in enumerate(gate_ids[j]):
            fold_of[info[i]['parent']] = fg[j][:, col]
    for j in triv_ids:
        for col, i in enumerate(triv_ids[j]):
            fold_of.setdefault(info[i]['parent'], ft[j][:, col])
    variants = {'gate': lambda i: info[i]['set'] in GATE_SETS,
                'whole_only': lambda i: info[i]['set'] == 'test_whole',
                'finer_only': lambda i: info[i]['set'] == 'test_finer',
                'without_gt_strict_fail': lambda i: info[i]['set'] in GATE_SETS and i not in gt_fail,
                'trivial_strata': lambda i: info[i]['set'] not in GATE_SETS}
    if miss_items:
        variants['gate_without_items_with_missing_cells'] = lambda i: info[i]['set'] in GATE_SETS and i not in miss_items
    # stage arrays
    arr = {}
    for j in range(1, T):
        ids = all_ids[j]
        fa = np.stack([fold_of[info[i]['parent']] for i in ids], 1)          # (M, N)
        masks = {v: np.array([f(i) for i in ids], dtype=float) for v, f in variants.items()}
        par = sorted({info[i]['parent'] for i in ids})
        pidx = np.array([par.index(info[i]['parent']) for i in ids])
        per_seed = {}
        for s in seeds:
            per_seed[s] = (np.array([[1 - COMB[K[(s, t, i)]] for i in ids] for t in range(j, T + 1)]),
                           np.array([[H1[(s, t, i)] for i in ids] for t in range(j, T + 1)], dtype=float),
                           np.array([[H2[(s, t, i)] for i in ids] for t in range(j, T + 1)], dtype=float))
        arr[j] = {'fa': fa, 'masks': masks, 'npar': len(par), 'pidx': pidx, 'per_seed': per_seed}

    def run_weights(Wfun, B):
        res = {v: {s: [] for s in seeds} for v in variants}
        for j in range(1, T):
            A = arr[j]
            Wbase = Wfun(j, A)                                   # (B, N)
            for v in variants:
                Wv = Wbase * A['masks'][v][None]
                for s in seeds:
                    U, h1, h2 = A['per_seed'][s]
                    res[v][s].append(stage_estimates(U, h1, h2, Wv, A['fa']))
        return {v: {s: combine(res[v][s]) for s in seeds} for v in variants}

    point = run_weights(lambda j, A: np.ones((1, len(A['pidx']))), 1)
    per_stage_point = {}
    for v in ('gate', 'whole_only', 'finer_only'):
        per_stage_point[v] = {}
        for s in seeds:
            d = {}
            for j in range(1, T):
                A = arr[j]
                U, h1, h2 = A['per_seed'][s]
                e = stage_estimates(U, h1, h2, A['masks'][v][None], A['fa'])
                d[stages[j - 1]] = None if np.isnan(e['E3'][0]) else float(e['E3'][0])
            per_stage_point[v][str(s)] = d
    rng = np.random.default_rng(BSEED)
    boots = {v: {s: {k: [] for k in KEYS} for s in seeds} for v in variants}
    chunk = 250
    for b0 in range(0, a.boot, chunk):
        Bc = min(chunk, a.boot - b0)
        draws = {j: rng.multinomial(arr[j]['npar'], np.full(arr[j]['npar'], 1 / arr[j]['npar']), size=Bc) for j in range(1, T)}
        r = run_weights(lambda j, A: draws[j][:, A['pidx']].astype(float), Bc)
        for v in variants:
            for s in seeds:
                for k in KEYS:
                    boots[v][s][k].append(r[v][s][k])

    def ci(x):
        x = np.sort(x[~np.isnan(x)])
        return [float(x[int(0.025 * len(x))]), float(x[int(0.975 * len(x)) - 1])] if len(x) else [None, None]

    summary = {}
    for v in variants:
        summary[v] = {}
        for k in KEYS:
            e = {}
            bs = {s: np.concatenate(boots[v][s][k]) for s in seeds}
            for s in seeds:
                e[str(s)] = {'point': float(point[v][s][k][0]), 'ci95': ci(bs[s])}
            if len(seeds) == 2:
                e['mean'] = {'point': (e['1']['point'] + e['2']['point']) / 2, 'ci95': ci((bs[1] + bs[2]) / 2)}
            summary[v][k] = e
    rep = {'experiment': 'N3', 'order': 't-2026-12-24-nsdt-fv-n3-forgetting', 'seeds': seeds, 'estimates': summary,
           'per_stage_E3': per_stage_point, 'missing_cells_count': len(missing), 'missing_cells': missing[:500],
           'passes_dropped_by_axiom_rule': dict(drops), 'gt_fail_strict_rule_items': sorted(gt_fail),
           'bootstrap': {'n': a.boot, 'seed': BSEED, 'unit': 'parent proof within stage', 'rng': 'numpy default_rng multinomial'},
           'items': {v: int(sum(arr[j]['masks'][v].sum() for j in range(1, T)) + sum(1 for i in all_ids[T] if variants[v](i)))
                     for v in variants}, 'M_splits': M_SPLITS}
    if len(seeds) == 2:
        g = summary['gate']['E3']
        f1, f2, fm = g['1']['point'], g['2']['point'], g['mean']['point']
        decision = 'mixed' if (f1 >= THRESH) != (f2 >= THRESH) else ('pass' if fm >= THRESH else 'fail')
        lo, hi = g['mean']['ci95']
        rep['gate'] = {'F_seed1': f1, 'F_seed2': f2, 'F_mean': fm, 'ci95_seed1': g['1']['ci95'],
                       'ci95_seed2': g['2']['ci95'], 'ci95_mean': [lo, hi], 'decision': decision, 'threshold': THRESH,
                       'mean_ci_excludes_5': bool(hi < THRESH or lo > THRESH), 'mean_ci_excludes_0': bool(lo > 0 or hi < 0)}
    # accuracy matrices (gate items) and one-distinct shares (all items of the row)
    mats = {}
    for s in seeds:
        m8, m4, one = {}, {}, {}
        for t in range(0, T + 1):
            for j in range(1, T + 1):
                if t > 0 and j > t + 1:
                    continue
                ids = gate_ids[j]
                m8.setdefault(t, {})[j] = float(np.mean([K[(s, t, i)] > 0 for i in ids]))
                m4.setdefault(t, {})[j] = float(np.mean([1 - COMB[K[(s, t, i)]] for i in ids]))
            ids = [i for j in range(1, T + 1) if t == 0 or j <= t + 1 for i in all_ids[j]]
            n1 = sum(1 for i in ids if D[(s, t, i)] == 1)
            one[t] = {'items': len(ids), 'one_distinct': n1, 'share': n1 / len(ids)}
        js = range(1, T + 1)
        mats[str(s)] = {'pass@8': {str(t): {str(j): v for j, v in r.items()} for t, r in m8.items()},
                        'pass@4_unbiased': {str(t): {str(j): v for j, v in r.items()} for t, r in m4.items()},
                        'one_distinct_per_row': {str(t): v for t, v in one.items()},
                        'LA_pass8': float(np.mean([m8[j][j] for j in js])),
                        'FWD_pass8': float(np.mean([m8[j - 1][j] for j in js])),
                        'ACC_pass4': float(np.mean([m4[T][j] for j in js])),
                        'BWT_pass4': float(np.mean([m4[T][j] - m4[j][j] for j in range(1, T)]))}
    rep['matrices'] = mats
    simp = ROOT / 'runs/N3/sim/sim.json'
    if simp.exists():
        sim = json.loads(simp.read_text())
        rep['plugin_null_bias_points_sim'] = {f"{o['scenario']}|rho {o['rho']}|rate x{o['rate_mult']}": o['E1']['bias']
                                              for o in sim['scenarios'] if o['true_F'] == 0}
    (out / 'report.json').write_text(json.dumps(rep, indent=1))
    f = lambda x: '-' if x is None else f'{100 * x:+.1f}'
    L = ['# N3 tables (generated by n3_report.py)', '']
    if 'gate' in rep:
        gg = rep['gate']
        L += [f"Gate (parent-cross-fitted F, mean of two seeds): {f(gg['F_mean'])} points, 95% CI [{f(gg['ci95_mean'][0])}, "
              f"{f(gg['ci95_mean'][1])}]; seed 1 {f(gg['F_seed1'])} [{f(gg['ci95_seed1'][0])}, {f(gg['ci95_seed1'][1])}], "
              f"seed 2 {f(gg['F_seed2'])} [{f(gg['ci95_seed2'][0])}, {f(gg['ci95_seed2'][1])}]; decision: {gg['decision']}; "
              f"CI of the mean excludes 5: {gg['mean_ci_excludes_5']}, excludes 0: {gg['mean_ci_excludes_0']}.", '']
    hdr = ' | '.join(f'seed {s} [95% CI]' for s in seeds) + (' | mean [95% CI]' if len(seeds) == 2 else '')
    L += [f'| items | estimator | {hdr} |', '|---|---|' + '---|' * (len(seeds) + (len(seeds) == 2))]
    for v in variants:
        for k in KEYS:
            e = summary[v][k]
            cols = [x for x in [str(s) for s in seeds] + (['mean'] if len(seeds) == 2 else [])]
            L.append(f"| {v} ({rep['items'][v]}) | {k} | " + ' | '.join(
                f"{f(e[c]['point'])} [{f(e[c]['ci95'][0])}, {f(e[c]['ci95'][1])}]" for c in cols) + ' |')
    L += ['', '## E3 per stage (point; gate, whole only, finer only)', '',
          '| stage | ' + ' | '.join(f'{v} seed {s}' for v in ('gate', 'whole_only', 'finer_only') for s in seeds) + ' |',
          '|---|' + '---|' * (3 * len(seeds))]
    for j in range(1, T):
        st = stages[j - 1]
        L.append(f'| {j} {st} | ' + ' | '.join(f(per_stage_point[v][str(s)][st]) for v in ('gate', 'whole_only', 'finer_only') for s in seeds) + ' |')
    for s in seeds:
        for name in ('pass@8', 'pass@4_unbiased'):
            L += ['', f'## Seed {s}, accuracy matrix a(t, j), {name}, gate items (rows t, columns j); one distinct candidate = items of the row (all strata) whose 8 samples are one candidate', '',
                  '| t \\ j | ' + ' | '.join(str(j) for j in range(1, T + 1)) + ' | one distinct candidate |',
                  '|' + '---|' * (T + 2)]
            for t in range(0, T + 1):
                r = mats[str(s)][name][str(t)]
                o = mats[str(s)]['one_distinct_per_row'][str(t)]
                L.append(f'| {t} | ' + ' | '.join(f"{100 * r[str(j)]:.1f}" if str(j) in r else '' for j in range(1, T + 1))
                         + f" | {o['one_distinct']}/{o['items']} ({100 * o['share']:.0f}%) |")
        m = mats[str(s)]
        L.append(f"\nSeed {s}: LA {100 * m['LA_pass8']:.1f}, FWD {100 * m['FWD_pass8']:.1f} (pass@8); ACC {100 * m['ACC_pass4']:.1f}, BWT {100 * m['BWT_pass4']:+.1f} (pass@4)")
    L += ['', f"Missing cells: {len(missing)}", f"Passes dropped by the axiom rule: {dict(drops)}",
          f"Items whose ground truth fails the strict rule (canary): {len(gt_fail)}",
          f"Plug-in F null bias (sim, points): {rep.get('plugin_null_bias_points_sim')}"]
    (out / 'report_tables.md').write_text('\n'.join(L) + '\n')
    print(json.dumps(rep.get('gate') or {s: summary['gate']['E3'][str(s)] for s in seeds}, indent=1))


if __name__ == '__main__':
    main()

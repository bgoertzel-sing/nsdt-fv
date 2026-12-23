#!/usr/bin/env python3
"""N1 sizes: simulations for the N2 G1 retry and the N3 forgetting rerun (order t-2026-12-23-nsdt-fv-n1-plan-extract).

Reproducible: fixed seed (--seed, default 20261223), inputs committed in runs/N1:
  c3_items.json.gz         C3's per-obligation sample outcomes (n1_c3_items.py; ids and pass bits only)
  finer_manifest.jsonl.gz  the finer obligations (n1_collect.py; ids, parent, stage, split, kind, trivial flag, L1)
Output: runs/N1/sizes.json and sizes.md.

Models (assumptions are marked ASSUMPTION in the output):
 G1 (N2). Per test item, the pass@8 outcomes of B6 and of the best frozen arm are a pair of Bernoulli variables
   drawn from a Gaussian copula: a latent normal pair with correlation r, thresholded at the arms' rates. r is
   fitted so that the phi coefficient at C3's G1 marginals (B6 curated 0.150, B1 retrieved 0.075 on the 160) equals
   C3's observed phi. Items of one parent proof share a latent cluster component with intra-cluster correlation rho
   (ASSUMPTION: rho is not measured on finer items before N2; 0, 0.3 and 0.6 are shown and the design uses 0.6).
   Estimator: the plan's G1 difference, stage average of per-stage means (as C3), and the pooled mean. Interval
   half-width: 1.96 x the standard deviation of the estimator over the simulated replicates (the analysis itself
   uses a parent-cluster bootstrap within stages). Decision: passes if the point estimate >= 10 points (plan).
 F (N3). Per item and model row t, the per-sample success probability is sigmoid(alpha_j + sigma*Z_i + tau*E_ti)
   with Z_i the item effect (shared in part by items of one parent, rho as above) and E_ti the row-to-row churn of
   one item between two trained models. sigma and tau are fitted to C3 B2 curated (columns with 2+ measured rows):
   the per-sample success rate, the pass@4 rate and the correlation of item pass@4 between consecutive rows; alpha_j
   reproduces each stage's mean. Forgetting of D points: the last row's logits drop by the shift that lowers the
   stage's expected pass@k by D (ASSUMPTION: forgetting happens at the end of the stream and equally in every
   stage; rows t >= j are otherwise exchangeable, i.e. no learning after stage j). F as the plan defines it:
   mean over j < T of max_{j<=t<=T-1} a(t, j) - a(T, j) (plug-in), which takes a maximum over noisy cells and is
   biased upward; a cross-fitted F (row chosen on samples 1-4, value read on samples 5-8, needs 8 samples per
   retention cell) and the own-stage difference a(j, j) - a(T, j) are shown next to it. Decision: G2 passes if the
   estimate >= 5 points (plan).
"""
import argparse
import gzip
import json
import math
from pathlib import Path
from statistics import NormalDist

import numpy as np

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / 'runs' / 'N1'
ND = NormalDist()


def sig(x):
    return 1.0 / (1.0 + np.exp(-x))


def load_c3():
    d = json.load(gzip.open(RUNS / 'c3_items.json.gz'))
    return d


# ---------------------------------------------------------------- G1 calibration and simulation
def g1_calibration(d):
    U = d['units']
    b6, b1 = U['qwen3-1.7b__B6__curated'], U['qwen3-1.7b__B1__retrieved']
    ids = sorted(b6)
    a = np.array([1 if '1' in b6[i][:8] else 0 for i in ids])
    b = np.array([1 if '1' in b1[i][:8] else 0 for i in ids])
    phi = float(np.corrcoef(a, b)[0, 1])
    return {'n': len(ids), 'p_b6': float(a.mean()), 'p_frozen': float(b.mean()), 'phi': phi,
            'table': {'11': int(((a == 1) & (b == 1)).sum()), '10': int(((a == 1) & (b == 0)).sum()),
                      '01': int(((a == 0) & (b == 1)).sum()), '00': int(((a == 0) & (b == 0)).sum())}}


def phi_of(r, p1, p2, rng, m=400000):
    z1 = rng.standard_normal(m)
    z2 = r * z1 + math.sqrt(1 - r * r) * rng.standard_normal(m)
    x = z1 < ND.inv_cdf(p1)
    y = z2 < ND.inv_cdf(p2)
    return float(np.corrcoef(x, y)[0, 1])


def fit_r(cal, rng):
    lo, hi = 0.0, 0.99
    for _ in range(22):
        mid = (lo + hi) / 2
        if phi_of(mid, cal['p_b6'], cal['p_frozen'], rng) < cal['phi']:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def g1_sim(rng, stage_clusters, p_frozen, delta, r, rho, reps):
    """stage_clusters: list over stages of arrays of cluster sizes. -> dict"""
    t1, t2 = ND.inv_cdf(min(0.999, p_frozen + delta)), ND.inv_cdf(p_frozen)
    est_avg, est_pool = [], []
    S = len(stage_clusters)
    sums = np.zeros((reps, S))
    ns = np.array([int(c.sum()) for c in stage_clusters])
    for s, cs in enumerate(stage_clusters):
        n, C = int(cs.sum()), len(cs)
        cl = np.repeat(np.arange(C), cs)
        uc1 = rng.standard_normal((reps, C))
        uc2 = r * uc1 + math.sqrt(1 - r * r) * rng.standard_normal((reps, C))
        e1 = rng.standard_normal((reps, n))
        e2 = r * e1 + math.sqrt(1 - r * r) * rng.standard_normal((reps, n))
        z1 = math.sqrt(rho) * uc1[:, cl] + math.sqrt(1 - rho) * e1
        z2 = math.sqrt(rho) * uc2[:, cl] + math.sqrt(1 - rho) * e2
        dlt = (z1 < t1).astype(float) - (z2 < t2).astype(float)
        sums[:, s] = dlt.sum(axis=1)
    ok = ns > 0
    est_avg = (sums[:, ok] / ns[ok]).mean(axis=1)
    est_pool = sums.sum(axis=1) / ns.sum()
    out = {}
    for k, e in (('stage_avg', est_avg), ('pooled', est_pool)):
        out[k] = {'mean': float(e.mean()), 'half_width': float(1.96 * e.std()),
                  'p_pass': float((e >= 0.10 - 1e-12).mean())}
    return out


# ---------------------------------------------------------------- F calibration and simulation
def f_targets(d, arm='B2', mode='curated'):
    U = d['units']
    st, tbs = d['stages'], d['test_by_stage']

    def unit(t):
        return U[f'qwen3-1.7b__base__s00__{mode}'] if t == 0 else U[f'qwen3-1.7b__{arm}__s{t:02d}__{mode}']
    per_stage = []
    succ, p4, cors = [], [], []
    for j, s in enumerate(st, 1):
        items = tbs[s]
        rows = list(range(j, len(st) + 1))
        M = np.array([[1 if '1' in unit(t)[i][:4] else 0 for i in items] for t in rows])
        Sx = np.array([[unit(t)[i][:4].count('1') / 4 for i in items] for t in rows])
        per_stage.append({'stage': s, 'n': len(items), 'rows': len(rows), 'pass4': float(M.mean()),
                          'sample_rate': float(Sx.mean())})
        if len(rows) >= 2:
            succ.append(Sx.mean())
            p4.append(M.mean())
            for k in range(len(rows) - 1):
                if M[k].std() > 0 and M[k + 1].std() > 0:
                    cors.append(np.corrcoef(M[k], M[k + 1])[0, 1])
    return {'per_stage': per_stage, 'sample_rate': float(np.mean(succ)), 'pass4': float(np.mean(p4)),
            'row_corr': float(np.mean(cors)), 'n_corr_pairs': len(cors)}


def alpha_for(mean_p4, sigma, tau, k=4, m=60000, seed=1):
    rng = np.random.default_rng(seed)
    z = rng.standard_normal(m) * math.hypot(sigma, tau)
    lo, hi = -15.0, 8.0
    for _ in range(32):
        mid = (lo + hi) / 2
        v = float((1 - (1 - sig(mid + z)) ** k).mean())
        if v < mean_p4:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def model_stats(sigma, tau, alphas, rng, n=4000):
    sr, p4, cs = [], [], []
    for a in alphas:
        z = rng.standard_normal(n)
        p1 = sig(a + sigma * z + tau * rng.standard_normal(n))
        p2 = sig(a + sigma * z + tau * rng.standard_normal(n))
        y1 = rng.random((n, 4)) < p1[:, None]
        y2 = rng.random((n, 4)) < p2[:, None]
        sr.append(y1.mean())
        a1, a2 = y1.any(1), y2.any(1)
        p4.append(a1.mean())
        if a1.std() > 0 and a2.std() > 0:
            cs.append(np.corrcoef(a1, a2)[0, 1])
    return float(np.mean(sr)), float(np.mean(p4)), float(np.mean(cs)) if cs else 0.0


def fit_f_model(tg, rng):
    stages = [s for s in tg['per_stage'] if s['rows'] >= 2 and s['pass4'] > 0]
    best = None
    for sigma in np.arange(0.5, 7.01, 0.5):
        for tau in np.arange(0.0, 3.01, 0.25):
            alphas = [alpha_for(s['pass4'], sigma, tau) for s in stages]
            sr, p4, c = model_stats(sigma, tau, alphas, rng)
            err = (((sr - tg['sample_rate']) / max(tg['sample_rate'], 1e-3)) ** 2 + ((p4 - tg['pass4']) / tg['pass4']) ** 2
                   + (c - tg['row_corr']) ** 2 * 4)
            if best is None or err < best[0]:
                best = (err, float(sigma), float(tau), sr, p4, c)
    return {'sigma': best[1], 'tau': best[2], 'fit_sample_rate': best[3], 'fit_pass4': best[4], 'fit_row_corr': best[5],
            'target_sample_rate': tg['sample_rate'], 'target_pass4': tg['pass4'], 'target_row_corr': tg['row_corr']}


def shift_for(alpha, sigma, tau, D, k, m=200000, seed=2):
    """logit shift s >= 0 such that expected pass@k drops by D at the last row"""
    rng = np.random.default_rng(seed)
    z = rng.standard_normal(m) * math.hypot(sigma, tau)
    base = float((1 - (1 - sig(alpha + z)) ** k).mean())
    if D <= 0:
        return 0.0
    if base - D <= 0.0005:
        return 30.0
    lo, hi = 0.0, 30.0
    for _ in range(40):
        mid = (lo + hi) / 2
        v = base - float((1 - (1 - sig(alpha - mid + z)) ** k).mean())
        if v < D:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def common_shift(alphas, sigma, tau, D, k=4, m=60000, seed=3):
    """one logit shift for the last row, the same in every stage, such that the mean over stages of the drop in
    expected pass@k equals D (the true F). Stages near 0 cannot lose D points; the others lose more."""
    rng = np.random.default_rng(seed)
    z = rng.standard_normal(m) * math.hypot(sigma, tau)
    base = [float((1 - (1 - sig(a + z)) ** k).mean()) for a in alphas]

    def drop(sh):
        return float(np.mean([b - float((1 - (1 - sig(a - sh + z)) ** k).mean()) for a, b in zip(alphas, base)]))
    if D <= 0:
        return 0.0
    lo, hi = 0.0, 30.0
    if drop(hi) < D:
        return hi
    for _ in range(36):
        mid = (lo + hi) / 2
        if drop(mid) < D:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def f_sim(rng, design, sigma, tau, D, rho, reps, k=4):
    """design: {'stage_p4': [...T], 'clusters': [array of cluster sizes per stage]} -> estimator distributions"""
    p4s, clus = design['stage_p4'], design['clusters']
    T = len(p4s)
    plug, cross, own = np.zeros(reps), np.zeros(reps), np.zeros(reps)
    plug_w = np.zeros(reps)
    ntot = sum(int(clus[j - 1].sum()) for j in range(1, T))
    alphas = [alpha_for(p4s[j - 1], sigma, tau, k=4) for j in range(1, T)]
    sh = common_shift(alphas, sigma, tau, D)
    for j in range(1, T):     # columns j = 1..T-1 (F averages j < T)
        cs = clus[j - 1]
        n, C = int(cs.sum()), len(cs)
        cl = np.repeat(np.arange(C), cs)
        a = alphas[j - 1]
        R = T - j + 1          # rows t = j..T
        z = math.sqrt(rho) * rng.standard_normal((reps, C))[:, cl] + math.sqrt(1 - rho) * rng.standard_normal((reps, n))
        e = rng.standard_normal((reps, R, n))
        logit = a + sigma * z[:, None, :] + tau * e
        logit[:, -1, :] -= sh
        p = sig(logit)
        y = rng.random((reps, R, n, 8 if k == 8 else 4)) < p[..., None]
        A = y[..., :4].any(-1).mean(-1)                # pass@4 on samples 1-4, (reps, R)
        plug += A[:, :-1].max(1) - A[:, -1]
        plug_w += (A[:, :-1].max(1) - A[:, -1]) * n / ntot
        own += A[:, 0] - A[:, -1]
        if k == 8:
            B = y[..., 4:8].any(-1).mean(-1)
            tstar = A[:, :-1].argmax(1)
            cross += B[np.arange(reps), tstar] - B[:, -1]
    plug /= (T - 1)
    own /= (T - 1)
    out = {'plugin': plug, 'plugin_itemweighted': plug_w, 'own': own}
    if k == 8:
        out['crossfit'] = cross / (T - 1)
    return out


def summarize(e, D):
    correct = (e >= 0.05 - 1e-12) if D >= 0.05 - 1e-12 else (e < 0.05 - 1e-12)
    return {'mean': float(e.mean()), 'sd': float(e.std()), 'half_width': float(1.96 * e.std()),
            'p_pass': float((e >= 0.05 - 1e-12).mean()), 'p_correct': float(correct.mean())}


# ---------------------------------------------------------------- GPU hours from C3's measured times
def c3_rates():
    """seconds per generated sample and per training example-epoch on the hub pod's RTX 3090, from C3's committed
    unit times (runs/C3/run/c3_report.json, runs/C3/g1/c2_report.json)"""
    C3 = HERE.parent / 'runs' / 'C3'
    rep = json.loads((C3 / 'run' / 'c3_report.json').read_text())
    g1 = json.loads((C3 / 'g1' / 'c2_report.json').read_text())
    tot = {}
    for u, v in rep['units'].items():
        k = 'base' if '__base__' in u else u.split('__')[1]
        t = tot.setdefault(k, [0, 0.0])
        t[0] += v['samples']
        t[1] += v['gpu_minutes'] or 0
    ut = g1['unit_times']
    n_g1 = 160 * 8
    b2_train = sum(v['minutes'] for k, v in rep['train'].items() if v and k.startswith('B2:'))
    wake = 2053
    return {'base_nothink_s_per_sample': 60 * tot['base'][1] / tot['base'][0],
            'adapter_nothink_s_per_sample': 60 * tot['B2'][1] / tot['B2'][0],
            'frozen_think_s_per_sample': 60 * (ut['qwen3-1.7b__B0__curated']['minutes'] +
                                               ut['qwen3-1.7b__B1__retrieved']['minutes']) / (2 * n_g1),
            'b6_eval_s_per_sample': 60 * (ut['qwen3-1.7b__B6__curated']['minutes'] +
                                          ut['qwen3-1.7b__B6__retrieved']['minutes']) / (2 * n_g1),
            'b6_train_s_per_example_epoch': 60 * ut['qwen3-1.7b__B6-train']['minutes'] / (2 * wake),
            'b2_train_s_per_example_epoch': 60 * b2_train / (2 * wake),
            'source': 'runs/C3/run/c3_report.json units/train, runs/C3/g1/c2_report.json unit_times'}


def gpu_n2(r, n_test, n_wake_extra, samples=8, finer_train_factor=1.0):
    frozen = 2 * n_test * samples * r['frozen_think_s_per_sample']
    train = (2053 + finer_train_factor * n_wake_extra) * 2 * r['b6_train_s_per_example_epoch']
    b6 = 2 * n_test * samples * r['b6_eval_s_per_sample']
    return {'frozen_B0_B1_h': frozen / 3600, 'B6_train_h': train / 3600, 'B6_eval_two_modes_h': b6 / 3600,
            'total_h': (frozen + train + b6) / 3600}


def gpu_n3(r, n_per_stage, train_per_stage, k_ret=4, modes=1, own_next=8):
    T = len(n_per_stage)
    base = sum(n_per_stage) * 8 * r['base_nothink_s_per_sample']
    ev = 0.0
    for t in range(1, T + 1):
        for j in range(1, min(T, t + 1) + 1):
            k = own_next if j >= t else k_ret
            ev += n_per_stage[j - 1] * k * r['adapter_nothink_s_per_sample']
    train = sum(train_per_stage) * 2 * r['b2_train_s_per_example_epoch']
    return {'base_row_h': modes * base / 3600, 'eval_h': modes * ev / 3600, 'train_h': train / 3600,
            'total_h': (modes * (base + ev) + train) / 3600}


# ---------------------------------------------------------------- designs from the finer manifest
def load_manifest():
    p = RUNS / 'finer_manifest.jsonl.gz'
    if not p.exists():
        return None
    return [json.loads(x) for x in gzip.open(p, 'rt') if x.strip()]


def clusters_by_stage(items, stages, cap=None, seed=0):
    rng = np.random.default_rng(seed)
    out = []
    for s in stages:
        byp = {}
        for it in items:
            if it['stage'] == s:
                byp.setdefault(it['parent'], []).append(it)
        sizes = []
        for p in sorted(byp):
            m = len(byp[p])
            sizes.append(min(m, cap) if cap else m)
        out.append(np.array(sizes, dtype=int))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', type=int, default=20261223)
    ap.add_argument('--reps', type=int, default=2000)
    ap.add_argument('--out', default=str(RUNS))
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    d = load_c3()
    stages = d['stages']
    res = {'seed': a.seed, 'reps': a.reps, 'assumptions': [], 'g1': {}, 'f': {}}
    A = res['assumptions']
    # ---- G1
    cal = g1_calibration(d)
    r = fit_r(cal, rng)
    res['g1']['calibration'] = dict(cal, copula_r=r)
    A.append('G1: B6 and frozen-arm pass@8 outcomes per item follow a Gaussian copula with C3\'s fitted correlation '
             f'(r = {r:.2f}, from phi = {cal["phi"]:.2f} on the 160); the same r holds for finer items.')
    A.append('Clustering: items of one parent proof share a latent component with intra-class correlation rho; rho is '
             'not measured before N2 (no model outcomes on finer items yet); 0, 0.3, 0.6 shown, design at 0.6.')
    man = load_manifest()
    designs = {}
    whole_test = {s: len(d['test_by_stage'][s]) for s in stages}
    designs['C3_160'] = [np.ones(n, dtype=int) for n in [14, 5, 33, 25, 14, 5, 47, 17]]
    if man is not None:
        test_parents = {}
        for it in man:
            if it['split'] == 'test' and it['kind'] == 'whole':
                test_parents.setdefault(it['stage'], 0)
                test_parents[it['stage']] += 1
        whole = [it for it in man if it['split'] == 'test' and it['kind'] == 'whole' and it.get('eligible', True)
                 and not it.get('trivial')]
        fin = [it for it in man if it['split'] == 'test' and it['kind'] != 'whole' and it.get('eligible', True)
               and not it.get('trivial')]
        designs['whole_all'] = clusters_by_stage(whole, stages)     # non-trivial whole test obligations
        for cap in (1, 2, 3, None):
            designs[f'finer_cap{cap or "all"}'] = clusters_by_stage(fin, stages, cap)
        designs['whole_all+finer_cap2'] = [np.concatenate([w, f]) for w, f in
                                           zip(designs['whole_all'], designs['finer_cap2'])]
        designs['whole_all+finer_all'] = [np.concatenate([w, f]) for w, f in
                                          zip(designs['whole_all'], designs['finer_capall'])]
        res['g1']['available'] = {k: [int(c.sum()) for c in v] for k, v in designs.items()}
    res['g1']['grid'] = []
    for name, dz in designs.items():
        for p0 in (0.075, 0.2, 0.35):
            for delta in (0.0, 0.06, 0.10, 0.14):
                for rho in ((0.0,) if name in ('C3_160', 'whole_all') else (0.0, 0.3, 0.6)):
                    o = g1_sim(rng, dz, p0, delta, r, rho, a.reps)
                    res['g1']['grid'].append({'design': name, 'n': int(sum(c.sum() for c in dz)),
                                              'parents': int(sum(len(c) for c in dz)), 'p_frozen': p0,
                                              'delta': delta, 'rho': rho, **o})
    # ---- F
    tg = f_targets(d)
    fm = fit_f_model(tg, rng)
    res['f']['targets'] = tg
    res['f']['model'] = fm
    A.append(f'F: logit-normal item model fitted to C3 B2 curated (sigma {fm["sigma"]}, tau {fm["tau"]}); stage means '
             'as C3 unless stated; forgetting at the end of the stream, equal in every stage; no learning after the '
             'own stage (rows t >= j exchangeable under no forgetting).')
    c3n = [44, 15, 64, 64, 43, 16, 64, 53]
    c3p = [s['pass4'] for s in tg['per_stage']]
    fdes = {'C3_as_run': {'stage_p4': c3p, 'clusters': [np.ones(n, dtype=int) for n in c3n]}}
    if man is not None:
        whole_n = [len([1 for it in whole if it['stage'] == s]) for s in stages]
        fin_c = clusters_by_stage(fin, stages, 2)
        fdes['whole_all_T8'] = {'stage_p4': c3p, 'clusters': [np.ones(n, dtype=int) for n in whole_n]}
        fdes['whole+finer_cap2_T8'] = {'stage_p4': c3p, 'clusters': [np.concatenate([np.ones(w, dtype=int), c])
                                                                     for w, c in zip(whole_n, fin_c)]}
        fin_all = clusters_by_stage(fin, stages, None)
        fdes['whole+finer_all_T8'] = {'stage_p4': c3p, 'clusters': [np.concatenate([np.ones(w, dtype=int), c])
                                                                    for w, c in zip(whole_n, fin_all)]}
        # lean-mlir back in (W = 2): stages ordered by window end date as plan 5.2, lean-mlir@w1 (2025-01-27) after
        # iris-lean@w1, lean-mlir@w2 (2025-12-01) last. ASSUMPTION: 150 test items per lean-mlir stage (a seeded
        # sample of the C1-prep source estimate of 2,520 and 2,378 test theorems), difficulty = median C3 stage.
        med = float(np.median(c3p))
        p10 = c3p[:3] + [med] + c3p[3:] + [med]
        cl10 = fdes['whole+finer_all_T8']['clusters']
        cl10 = cl10[:3] + [np.ones(150, dtype=int)] + cl10[3:] + [np.ones(150, dtype=int)]
        fdes['whole+finer_all_T10_leanmlir'] = {'stage_p4': p10, 'clusters': cl10}
        # sensitivity (ASSUMPTION check): finer items easier than whole obligations, every stage +15 points pass@4
        fdes['whole+finer_cap2_T8_easier'] = {'stage_p4': [min(0.9, p + 0.15) for p in c3p],
                                              'clusters': fdes['whole+finer_cap2_T8']['clusters']}
        # W = 4: every window split in two, items halved per stage, stage difficulty kept
        fdes['whole+finer_cap2_T16'] = {'stage_p4': [p for p in c3p for _ in (0, 1)],
                                        'clusters': [x for w, c in zip(whole_n, fin_c) for x in
                                                     (np.concatenate([np.ones(w // 2, dtype=int), c[: len(c) // 2]]),
                                                      np.concatenate([np.ones(w - w // 2, dtype=int), c[len(c) // 2:]]))]}
    res['f']['designs'] = {k: {'T': len(v['stage_p4']), 'items_per_stage': [int(c.sum()) for c in v['clusters']]}
                           for k, v in fdes.items()}
    res['f']['grid'] = []
    for name, ds in fdes.items():
        for k in (4, 8):
            for rho in ((0.0,) if name == 'C3_as_run' else (0.0, 0.6)):
                for D in (0.0, 0.025, 0.05, 0.075):
                    e = f_sim(rng, ds, fm['sigma'], fm['tau'], D, rho, a.reps // 2 if k == 8 else a.reps, k)
                    row = {'design': name, 'k': k, 'rho': rho, 'D': D}
                    for est, v in e.items():
                        row[est] = summarize(v, D)
                    res['f']['grid'].append(row)
    Path(a.out, 'sizes.json').write_text(json.dumps(res, indent=1))
    print(json.dumps({'g1_cal': res['g1']['calibration'], 'f_model': fm}, indent=1))


if __name__ == '__main__':
    main()

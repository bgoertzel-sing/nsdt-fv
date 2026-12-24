#!/usr/bin/env python3
"""N3 estimator simulation (order t-2026-12-24-nsdt-fv-n3-forgetting, Do 1; docs/N_PLAN.md section 4a).

  python3 nsdt_fv/n3/n3_sim.py [--reps 2000] [--out nsdt_fv/runs/N3/sim]

Question: the cross-fitted F of N_PLAN section 4 picks the best row on samples 1-4 and reads it on samples 5-8. When a
trained model's 8 samples are mostly identical, the two halves are not independent and the upward bias of the maximum
can come back. This script measures the sample agreement and the row-to-row churn in C3's B2 curated cells and the
agreement in N2's B6 curated cells, fits a cell model to them, and simulates the N3 design (T = 8, the gate items of
runs/N2/sets.json, two training seeds) for three estimators of F:

  E1 plug-in        the plan's formula on samples 1-4: mean over j < T of max_{j<=t<T} a(t,j) - a(T,j), a = pass@4
  E2 sample-cross   row t* chosen on samples 1-4 (pass@4), F_j read on samples 5-8 (pass@4)            (N_PLAN 4)
  E3 parent-cross   a(t,j) = mean over items of the unbiased pass@4 estimate from all 8 samples
                    (1 - C(8-c,4)/C(8,4), c = successes); the parents of stage j are split in two halves; t* is chosen
                    on one half and F_j read on the other, both ways, weighted by the halves' items; averaged over
                    M = 32 fixed splits

Cell model (fitted, not assumed): item i of stage j has a latent logit theta_i = mu_j + sigma (sqrt(rho) u_parent +
sqrt(1-rho) z_i); the cell of row t has p = sigmoid(theta_i + tau e_ti - delta [t = T]) with a fresh e_ti per row and per
training seed (item x row churn); with probability c the cell is collapsed (all 8 samples are one candidate, one
Bernoulli(p) outcome), otherwise the 8 samples are independent Bernoulli(p). mu_j matches C3's B2 curated pass@4 of
stage j over its retention rows t >= j; (sigma, tau, c) match three moments of C3's B2 curated cells: P(all 8 pass | any
pass) in 8-sample cells, and P(solved@4 at t+1 | solved@4 at t) and P(solved@4 at t+1 | not solved at t) for retention
cells. The high-agreement scenario refits c alone to N2's B6 curated P(all 8 | any). Forgetting: one logit drop delta at
row T on every stage j < T, set so that the mean over j < T of the population pass@4 drop is the true F.
Inputs: runs/N3/sim/c3_b2_samples.jsonl.gz (n3_c3export.py on the pod, sha256 in SHA256SUMS), runs/N2/outcomes.jsonl.gz,
runs/N2/sets.json. Seed 20261224. Output: runs/N3/sim/sim.json and sim.md.
"""
import argparse
import gzip
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261224
T = 8
M_SPLITS = 32
GH_X, GH_W = np.polynomial.hermite_e.hermegauss(40)
GH_W = GH_W / GH_W.sum()


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


# ------------------------------------------------------------------ calibration targets
def c3_targets():
    cells = defaultdict(list)
    for line in gzip.open(ROOT / 'runs/N3/sim/c3_b2_samples.jsonl.gz', 'rt'):
        r = json.loads(line)
        if r['unit'].endswith('__curated') and '__B2__' in r['unit']:
            t = int(r['unit'].split('__s')[1][:2])
            cells[(t, r['id'])].append((r['k'], r['ok'], r['cand']))
    stage = {}
    for line in gzip.open(ROOT / 'runs/N3/sim/c3_b2_samples.jsonl.gz', 'rt'):
        r = json.loads(line)
        stage[r['id']] = r['stage']
    s4 = {}
    all8, any8, one_distinct, n8 = 0, 0, 0, 0
    for (t, i), v in cells.items():
        v = sorted(v)
        s4[(t, i)] = any(ok for k, ok, _ in v if k < 4)
        if len(v) == 8:
            n8 += 1
            one_distinct += len({c for _, _, c in v}) == 1
            if any(ok for _, ok, _ in v):
                any8 += 1
                all8 += all(ok for _, ok, _ in v)
    rate = {}
    for j in range(1, T + 1):
        xs = [s4[(t, i)] for (t, i) in s4 if stage[i] == j and t >= j]
        rate[j] = sum(xs) / len(xs)
    ss = sn = ns = nn = 0
    for (t, i), v in s4.items():
        j = stage[i]
        if t >= j and t + 1 <= T and (t + 1, i) in s4:
            w = s4[(t + 1, i)]
            if v:
                sn += 1
                ss += w
            else:
                nn += 1
                ns += w
    return {'rate_by_stage': rate, 'P_all8_given_any': all8 / any8, 'cells8': n8, 'cells8_solved': any8,
            'one_distinct_share_8': one_distinct / n8, 'P_next_given_solved': ss / sn, 'P_next_given_unsolved': ns / nn,
            'pairs_solved': sn, 'pairs_unsolved': nn}


def n2_targets():
    cells = defaultdict(list)
    for line in gzip.open(ROOT / 'runs/N2/outcomes.jsonl.gz', 'rt'):
        r = json.loads(line)
        if r['unit'] == 'qwen3-1.7b__B6__curated':
            cells[r['id']].append((r['result'] == 'pass' and not r.get('sorry'), r['cand']))
    solved = [v for v in cells.values() if any(ok for ok, _ in v)]
    return {'P_all8_given_any': sum(all(ok for ok, _ in v) for v in solved) / len(solved), 'cells': len(cells),
            'solved': len(solved), 'one_distinct_share': sum(len({c for _, c in v}) == 1 for v in cells.values()) / len(cells)}


# ------------------------------------------------------------------ cell model moments (quadrature)
def p_grid(mu, sigma, tau):
    """p over the (theta, e) quadrature grid: shape (40, 40); theta index first."""
    th = mu + sigma * GH_X
    return sigmoid(th[:, None] + tau * GH_X[None, :])


def solved4(p, c):
    return c * p + (1 - c) * (1 - (1 - p) ** 4)


def solve_mu(rate, sigma, tau, c):
    lo, hi = -15.0, 15.0
    for _ in range(60):
        mid = (lo + hi) / 2
        v = (solved4(p_grid(mid, sigma, tau), c) @ GH_W) @ GH_W
        lo, hi = (mid, hi) if v < rate else (lo, mid)
    return (lo + hi) / 2


def moments(rates, sigma, tau, c, weights):
    num_a = den_a = ss = s1 = ns = n1 = 0.0
    for j, r in rates.items():
        w = weights[j]
        mu = solve_mu(r, sigma, tau, c)
        p = p_grid(mu, sigma, tau)
        any8 = c * p + (1 - c) * (1 - (1 - p) ** 8)
        all8 = c * p + (1 - c) * p ** 8
        num_a += w * ((all8 @ GH_W) @ GH_W)
        den_a += w * ((any8 @ GH_W) @ GH_W)
        g = solved4(p, c) @ GH_W            # per theta, averaged over the row's churn
        ss += w * (g * g) @ GH_W
        s1 += w * g @ GH_W
        ns += w * ((1 - g) * g) @ GH_W
        n1 += w * (1 - g) @ GH_W
    return {'P_all8_given_any': num_a / den_a, 'P_next_given_solved': ss / s1, 'P_next_given_unsolved': ns / n1}


def fit(tg, tau_fixed=None):
    rates = tg['rate_by_stage']
    weights = {j: 1.0 for j in rates}
    best = None
    for sigma in np.arange(0.25, 8.01, 0.25):
        for tau in (np.arange(0.0, 4.01, 0.25) if tau_fixed is None else [tau_fixed]):
            for c in np.arange(0.0, 0.951, 0.05):
                m = moments(rates, sigma, tau, c, weights)
                err = sum((m[k] - tg[k]) ** 2 for k in ('P_all8_given_any', 'P_next_given_solved', 'P_next_given_unsolved'))
                if best is None or err < best[0]:
                    best = (err, float(sigma), float(tau), float(c), m)
    return {'sigma': best[1], 'tau': best[2], 'c': best[3], 'fitted_moments': best[4], 'sq_error': best[0]}


def fit_c(tg_all8, rates, sigma, tau):
    best = None
    for c in np.arange(0.0, 1.0001, 0.01):
        m = moments(rates, sigma, tau, c, {j: 1.0 for j in rates})
        err = (m['P_all8_given_any'] - tg_all8) ** 2
        if best is None or err < best[0]:
            best = (err, float(c), m['P_all8_given_any'])
    return {'c': best[1], 'fitted_P_all8_given_any': best[2]}


# ------------------------------------------------------------------ N3 design
def design():
    s = json.loads((ROOT / 'runs/N2/sets.json').read_text())
    stages = s['stages']
    items = []
    for k in ('test_whole', 'test_finer'):
        for j, st in enumerate(stages, 1):
            for i in s['sets'][k]['ids'][st]:
                items.append((j, i.split('#')[0], i))
    items.sort()
    stage = np.array([j for j, _, _ in items])
    parents = sorted({p for _, p, _ in items})
    pidx = {p: n for n, p in enumerate(parents)}
    par = np.array([pidx[p] for _, p, _ in items])
    return stages, stage, par, len(parents)


def delta_for(F, mus, sigma, tau, c):
    """Logit drop at row T giving a mean population pass@4 drop of F over stages j < T."""
    def drop(d):
        out = []
        for j in range(1, T):
            th = mus[j] + sigma * GH_X
            a = (solved4(sigmoid(th[:, None] + tau * GH_X[None, :]), c) @ GH_W) @ GH_W
            b = (solved4(sigmoid(th[:, None] + tau * GH_X[None, :] - d), c) @ GH_W) @ GH_W
            out.append(a - b)
        return float(np.mean(out))
    if F <= 0:
        return 0.0
    lo, hi = 0.0, 10.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if drop(mid) < F else (lo, mid)
    return (lo + hi) / 2


def F_estimators(k1, k2, stage, folds):
    """k1, k2: (R, S, T, N) successes on samples 1-4 / 5-8 (rows 1..T on axis 2). folds: (R, M, N) bool (half A).
    Returns E1, E2, E3 of shape (R, S) and item-weighted E3."""
    s4a = (k1 > 0).astype(np.float32)
    s4b = (k2 > 0).astype(np.float32)
    kt = k1 + k2
    comb = np.array([math.comb(8 - c, 4) / math.comb(8, 4) for c in range(9)], dtype=np.float32)
    u = 1.0 - comb[kt]
    e1, e2, e3 = [], [], []
    for j in range(1, T):
        m = stage == j
        rows = list(range(j - 1, T - 1))         # row index (0-based) j..T-1
        A = s4a[..., m].mean(-1)                 # (R, S, T)
        B = s4b[..., m].mean(-1)
        e1.append(A[..., rows].max(-1) - A[..., T - 1])
        ts = np.array(rows)[A[..., rows].argmax(-1)]
        e2.append(np.take_along_axis(B, ts[..., None], -1)[..., 0] - B[..., T - 1])
        uj = u[..., m]                           # (R, S, T, Nj)
        fa = folds[:, :, m].astype(np.float32)   # (R, M, Nj)
        fb = 1.0 - fa
        na = fa.sum(-1)                          # (R, M)
        nb = fb.sum(-1)
        sa = np.einsum('rstn,rmn->rsmt', uj, fa) / np.maximum(na, 1)[:, None, :, None]
        sb = np.einsum('rstn,rmn->rsmt', uj, fb) / np.maximum(nb, 1)[:, None, :, None]
        ta = np.array(rows)[sa[..., rows].argmax(-1)]          # chosen on A, read on B
        tb = np.array(rows)[sb[..., rows].argmax(-1)]
        dB = np.take_along_axis(sb, ta[..., None], -1)[..., 0] - sb[..., T - 1]
        dA = np.take_along_axis(sa, tb[..., None], -1)[..., 0] - sa[..., T - 1]
        w = (nb[:, None, :] * dB + na[:, None, :] * dA) / (na + nb)[:, None, :]
        e3.append(w.mean(-1))
    return np.mean(e1, 0), np.mean(e2, 0), np.mean(e3, 0)


def fold_matrix(rng, R, stage, par, npar):
    """M half-splits of the parents within each stage: (R, M, N) bool."""
    out = np.zeros((R, M_SPLITS, len(stage)), dtype=bool)
    for j in range(1, T + 1):
        m = stage == j
        ps = np.unique(par[m])
        pos = np.searchsorted(ps, par[m])
        rank = rng.random((R, M_SPLITS, len(ps))).argsort(-1).argsort(-1)
        out[:, :, m] = (rank < len(ps) // 2)[:, :, pos]
    return out


def simulate(params, mus, F, design_, R, rng, rho):
    _, stage, par, npar = design_
    sigma, tau, c = params['sigma'], params['tau'], params['c']
    d = delta_for(F, mus, sigma, tau, c)
    N = len(stage)
    S = 2
    res = {'E1': [], 'E2': [], 'E3': []}
    chunk = 100
    for r0 in range(0, R, chunk):
        Rc = min(chunk, R - r0)
        u_p = rng.standard_normal((Rc, npar))
        z = rng.standard_normal((Rc, N))
        th = np.array([mus[j] for j in stage])[None, :] + sigma * (math.sqrt(rho) * u_p[:, par] + math.sqrt(1 - rho) * z)
        e = rng.standard_normal((Rc, S, T, N))
        lg = th[:, None, None, :] + tau * e
        lg[:, :, T - 1, :] -= d * (stage < T)[None, None, :]
        p = sigmoid(lg)
        col = rng.random((Rc, S, T, N)) < c
        b1 = rng.binomial(4, p)
        b2 = rng.binomial(4, p)
        one = (rng.random((Rc, S, T, N)) < p) * 4
        k1 = np.where(col, one, b1)
        k2 = np.where(col, one, b2)
        folds = fold_matrix(rng, Rc, stage, par, npar)
        e1, e2, e3 = F_estimators(k1, k2, stage, folds)
        res['E1'].append(e1)
        res['E2'].append(e2)
        res['E3'].append(e3)
    out = {'true_F': F, 'delta_logit': d}
    Fp = F * 100                                 # true F in points
    for k, v in res.items():
        v = np.concatenate(v) * 100              # points; (R, S)
        mean = v.mean(1)
        p_pass = float(np.mean((mean >= 5) & (v.min(1) >= 5)))
        p_fail = float(np.mean((mean < 5) & (v.max(1) < 5)))
        p_mixed = 1 - p_pass - p_fail
        out[k] = {'mean_of_mean': round(float(mean.mean()), 2), 'bias': round(float(mean.mean() - Fp), 2),
                  'half_width_mean': round(1.96 * float(mean.std()), 2),
                  'half_width_one_seed': round(1.96 * float(v[:, 0].std()), 2),
                  'P_pass': round(p_pass, 3), 'P_fail': round(p_fail, 3), 'P_mixed': round(p_mixed, 3),
                  'P_right': round(p_pass if Fp >= 5 else p_fail, 3)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reps', type=int, default=2000)
    ap.add_argument('--out', default=str(ROOT / 'runs/N3/sim'))
    a = ap.parse_args()
    rng = np.random.default_rng(SEED)
    tc3 = c3_targets()
    tn2 = n2_targets()
    rates = {int(k): v for k, v in tc3['rate_by_stage'].items()}
    low = fit(tc3)
    high = dict(low, **fit_c(tn2['P_all8_given_any'], rates, low['sigma'], low['tau']))
    des = design()
    scen = []
    sens = {}
    for tau in (0.5, 1.0):                     # sensitivity: item x row churn forced in, the rest refitted
        lt = fit(tc3, tau_fixed=tau)
        sens[tau] = (lt, dict(lt, **fit_c(tn2['P_all8_given_any'], rates, lt['sigma'], lt['tau'])))
    runs = [(name, prm, rho, rmult, None) for name, prm in (('C3-B2 agreement', low), ('N2-B6 agreement', high))
            for rho in (0.3, 0.6) for rmult in (1.0, 2.0)]
    runs += [(f'{name}, tau forced {tau}', sens[tau][k], 0.3, 1.0, tau) for tau in sens
             for k, name in ((0, 'C3-B2 agreement'), (1, 'N2-B6 agreement'))]
    for name, prm, rho, rmult, ftau in runs:
        rr = {j: min(0.9, v * rmult) for j, v in rates.items()}
        mus = {j: solve_mu(rr[j], prm['sigma'], prm['tau'], prm['c']) for j in rr}
        reps = a.reps if (rho == 0.3 and rmult == 1.0 and ftau is None) else max(200, a.reps // 4)
        for F in (0.0, 0.025, 0.05, 0.075):
            o = simulate(prm, mus, F, des, reps, rng, rho)
            o.update(scenario=name, rho=rho, rate_mult=rmult, reps=reps, true_F=F * 100,
                     sigma=prm['sigma'], tau=prm['tau'], c=prm['c'])
            scen.append(o)
            print(json.dumps({k: o[k] for k in ('scenario', 'rho', 'rate_mult', 'true_F')}),
                  {k: (o[k]['bias'], o[k]['half_width_mean'], o[k]['P_right']) for k in ('E1', 'E2', 'E3')}, flush=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    js = {'seed': SEED, 'reps_main': a.reps, 'M_splits': M_SPLITS, 'T': T, 'targets_c3_b2_curated': tc3,
          'targets_n2_b6_curated': tn2, 'fit_low_agreement': low, 'fit_high_agreement': high,
          'fit_tau_forced': {str(t): {'low': v[0], 'high': v[1]} for t, v in sens.items()},
          'design': {'items': int(len(des[1])), 'parents': des[3],
                     'items_per_stage': {s: int((des[1] == j).sum()) for j, s in enumerate(des[0], 1)}},
          'scenarios': scen}
    (out / 'sim.json').write_text(json.dumps(js, indent=1, default=float))
    L = ['# N3 estimator simulation (n3_sim.py; generated)', '',
         f"C3 B2 curated targets: P(all 8 | any) = {tc3['P_all8_given_any']:.3f} over {tc3['cells8_solved']} solved 8-sample cells "
         f"(one distinct candidate in {tc3['one_distinct_share_8']:.1%} of 8-sample cells); P(solved@4 at t+1 | solved at t) = "
         f"{tc3['P_next_given_solved']:.3f} ({tc3['pairs_solved']} pairs), | not solved = {tc3['P_next_given_unsolved']:.3f}.",
         f"N2 B6 curated: P(all 8 | any) = {tn2['P_all8_given_any']:.3f} over {tn2['solved']} solved items; one distinct "
         f"candidate in {tn2['one_distinct_share']:.1%} of {tn2['cells']} items.",
         f"Fit (C3 agreement): sigma {low['sigma']}, tau {low['tau']}, c {low['c']}; moments {json.dumps({k: round(v, 3) for k, v in low['fitted_moments'].items()})}.",
         f"High agreement (N2 B6): c {high['c']} (fitted P(all 8 | any) {high['fitted_P_all8_given_any']:.3f}).",
         'Sensitivity, item x row churn forced in: ' + '; '.join(
             f"tau {t}: sigma {v[0]['sigma']}, c {v[0]['c']} (moments {json.dumps({k: round(x, 3) for k, x in v[0]['fitted_moments'].items()})}), high-agreement c {v[1]['c']}"
             for t, v in sens.items()) + '.', '',
         '| agreement | rho | rate x | true F | E1 plug-in: bias / hw / P(right) | E2 sample-cross: bias / hw / P(right) | E3 parent-cross: bias / hw (mean of 2 seeds) / hw (1 seed) / P(pass, mixed, fail) / P(right) | reps |',
         '|---|---|---|---|---|---|---|---|']
    for o in scen:
        e1, e2, e3 = o['E1'], o['E2'], o['E3']
        L.append(f"| {o['scenario']} | {o['rho']} | {o['rate_mult']} | {o['true_F']:.1f} | {e1['bias']:+.2f} / {e1['half_width_mean']:.2f} / {e1['P_right']:.2f} | "
                 f"{e2['bias']:+.2f} / {e2['half_width_mean']:.2f} / {e2['P_right']:.2f} | {e3['bias']:+.2f} / {e3['half_width_mean']:.2f} / "
                 f"{e3['half_width_one_seed']:.2f} / ({e3['P_pass']:.2f}, {e3['P_mixed']:.2f}, {e3['P_fail']:.2f}) / {e3['P_right']:.2f} | {o['reps']} |")
    (out / 'sim.md').write_text('\n'.join(L) + '\n')


if __name__ == '__main__':
    main()

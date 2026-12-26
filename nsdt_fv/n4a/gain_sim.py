#!/usr/bin/env python3
"""N4A Do 4 / A6: how large must the learning gain per stage be for 5 points of forgetting to be measurable?

  python3 nsdt_fv/n4a/gain_sim.py [--reps 1000] [--out nsdt_fv/runs/N4A/gain]

Written before any pilot result exists. It reuses N3's simulation (nsdt_fv/n3/n3_sim.py) unchanged: the same cell
model fitted to C3's B2 curated cells (latent item logit, item x row churn tau, collapse probability c of the 8
samples), the same per-stage base rates (C3 B2 curated pass@4), and N3's gate estimator E3 (cross-fit over parent
proofs, mean of two training seeds, M = 32 splits). What it adds is LEARNING, which N3's simulation did not model:

  row t = the model after training on stages 1..t (row 0 = before stage 1); stage j's test items are scored on rows
  j-1 .. T. Training on stage j adds a logit shift lambda to its items from row j on (the gain). At the last row T a
  fraction r of that shift is lost on every stage j < T (forgetting). Own-stage gain g = population pass@4 at row j
  minus row j-1; true F = mean over j < T of the population pass@4 drop from row T-1 to row T (= N3's definition, the
  best row being any row j..T-1, which all carry the full shift).

'Measurable' = a one-sided level-2.5% test on E3 (mean of two seeds) against the null of the same gain and r = 0
(critical value = the 97.5% quantile of E3 under that null) rejects with probability >= 0.8 when the true F is 5.
For each design (T, test items per stage, parents per stage) and assumed lost fraction r, it finds the smallest own-stage
gain g (pass@4 points) at which F reaches 5 points AND the power is >= 0.8. Seed 20261226.
"""
import argparse
import importlib.util
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261226
_spec = importlib.util.spec_from_file_location('n3_sim', ROOT / 'n3' / 'n3_sim.py')
n3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(n3)


def pop_pass4(mu, shift, sigma, tau, c):
    p = n3.sigmoid((mu + sigma * n3.GH_X)[:, None] + tau * n3.GH_X[None, :] + shift)
    return float((n3.solved4(p, c) @ n3.GH_W) @ n3.GH_W)


def lam_for_gain(g, mus, sigma, tau, c):
    """Logit shift giving a mean own-stage population pass@4 gain of g (fraction) over the stages."""
    def gain(l):
        return float(np.mean([pop_pass4(m, l, sigma, tau, c) - pop_pass4(m, 0.0, sigma, tau, c) for m in mus]))
    lo, hi = 0.0, 12.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if gain(mid) < g else (lo, mid)
    return (lo + hi) / 2


def true_F(lam, r, mus, sigma, tau, c, T):
    return float(np.mean([pop_pass4(m, lam, sigma, tau, c) - pop_pass4(m, lam * (1 - r), sigma, tau, c)
                          for m in mus[:T - 1]]))


def design(T, n_items, n_par):
    stage = np.repeat(np.arange(1, T + 1), n_items)
    par = np.concatenate([(j - 1) * n_par + (np.arange(n_items) % n_par) for j in range(1, T + 1)])
    return stage, par, T * n_par


def sim_E3(prm, mus, lam, r, T, n_items, n_par, R, rng, rho=0.3):
    n3.T = T                                   # n3_sim's estimator reads the module-level T
    stage, par, npar = design(T, n_items, n_par)
    sigma, tau, c = prm['sigma'], prm['tau'], prm['c']
    N, S = len(stage), 2
    mu_i = np.array([mus[j - 1] for j in stage])
    est, gains = [], []
    for r0 in range(0, R, 100):
        Rc = min(100, R - r0)
        u_p = rng.standard_normal((Rc, npar))
        z = rng.standard_normal((Rc, N))
        th = mu_i[None, :] + sigma * (math.sqrt(rho) * u_p[:, par] + math.sqrt(1 - rho) * z)
        e = rng.standard_normal((Rc, S, T + 1, N))           # rows 0..T
        rows = np.arange(T + 1)[:, None]
        shift = lam * (rows >= stage[None, :])                 # (T+1, N)
        shift = shift.astype(float)
        shift[T, stage < T] = lam * (1 - r)
        p = n3.sigmoid(th[:, None, None, :] + tau * e + shift[None, None])
        col = rng.random((Rc, S, T + 1, N)) < c
        one = (rng.random((Rc, S, T + 1, N)) < p) * 4
        k1 = np.where(col, one, rng.binomial(4, p))
        k2 = np.where(col, one, rng.binomial(4, p))
        folds = n3.fold_matrix(rng, Rc, stage, par, npar)
        _, _, e3 = n3.F_estimators(k1[:, :, 1:], k2[:, :, 1:], stage, folds)
        est.append(e3.mean(1) * 100)
        s4 = ((k1 + k2) > 0)                                    # any of 8 (own-stage gain readout, pass@8)
        comb = np.array([math.comb(8 - cc, 4) / math.comb(8, 4) for cc in range(9)])
        u = 1 - comb[k1 + k2]
        g = np.mean([u[:, :, j, stage == j].mean(-1) - u[:, :, j - 1, stage == j].mean(-1) for j in range(1, T + 1)], 0)
        gains.append(g.mean(1) * 100)
    return np.concatenate(est), np.concatenate(gains)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reps', type=int, default=1000)
    ap.add_argument('--out', default=str(ROOT / 'runs/N4A/gain'))
    a = ap.parse_args()
    rng = np.random.default_rng(SEED)
    tc3 = n3.c3_targets()
    prm = n3.fit(tc3)
    rates = [tc3['rate_by_stage'][j] for j in sorted(tc3['rate_by_stage'])]
    designs = [(8, 60, 30), (8, 110, 55), (10, 60, 30), (12, 60, 30), (8, 200, 100)]
    gains = [0.05, 0.075, 0.10, 0.125, 0.15, 0.20, 0.25, 0.30]
    rs = [1.0, 0.5, 0.25]
    rows = []
    for T, n_items, n_par in designs:
        mus = [n3.solve_mu(rates[(j) % len(rates)], prm['sigma'], prm['tau'], prm['c']) for j in range(T)]
        for g in gains:
            lam = lam_for_gain(g, mus, prm['sigma'], prm['tau'], prm['c'])
            null, gn = sim_E3(prm, mus, lam, 0.0, T, n_items, n_par, a.reps, rng)
            crit = float(np.quantile(null, 0.975))
            for r in rs:
                F = true_F(lam, r, mus, prm['sigma'], prm['tau'], prm['c'], T) * 100
                alt, ga = sim_E3(prm, mus, lam, r, T, n_items, n_par, a.reps, rng)
                row = {'T': T, 'test_items_per_stage': n_items, 'parents_per_stage': n_par, 'gain_pts': g * 100,
                       'lambda_logit': round(lam, 3), 'r_lost': r, 'true_F_pts': round(F, 2),
                       'null_mean': round(float(null.mean()), 2), 'null_crit975': round(crit, 2),
                       'E3_mean': round(float(alt.mean()), 2), 'E3_sd': round(float(alt.std()), 2),
                       'power': round(float(np.mean(alt > crit)), 3),
                       'own_gain_hat_mean': round(float(ga.mean()), 2), 'own_gain_hat_sd': round(float(ga.std()), 2),
                       'reps': a.reps}
                rows.append(row)
                print(json.dumps(row), flush=True)
    need = []
    for T, n_items, n_par in designs:
        for r in rs:
            ok = [x for x in rows if (x['T'], x['test_items_per_stage'], x['r_lost']) == (T, n_items, r)
                  and x['true_F_pts'] >= 5 and x['power'] >= 0.8]
            need.append({'T': T, 'test_items_per_stage': n_items, 'parents_per_stage': n_par, 'r_lost': r,
                         'min_gain_pts': min([x['gain_pts'] for x in ok]) if ok else None})
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    js = {'seed': SEED, 'reps': a.reps, 'fit': prm, 'base_rates_c3_b2': rates, 'rho': 0.3, 'samples_per_cell': 8,
          'training_seeds': 2, 'estimator': 'N3 E3 (parent cross-fit, M=32), mean of 2 seeds',
          'rows': rows, 'needed_gain': need}
    (out / 'gain_sim.json').write_text(json.dumps(js, indent=1, default=float))
    L = ['# N4A needed gain per stage (gain_sim.py; generated)', '',
         f"Cell model = N3's fit to C3 B2 curated cells: sigma {prm['sigma']}, tau {prm['tau']}, c {prm['c']}; base pass@4 per stage "
         f"= C3 B2 curated rates {', '.join(f'{x:.3f}' for x in rates)} (cycled); rho 0.3; 8 samples per cell; 2 training seeds; "
         f"E3 mean of seeds; one-sided 2.5% test against the same gain with nothing lost; {a.reps} replications per cell.", '',
         '## Smallest own-stage gain (pass@4 points) at which true F >= 5 and power >= 0.8', '',
         '| T | test items/stage | parents/stage | share of gain lost by the end r | needed gain |', '|---|---|---|---|---|']
    for x in need:
        L.append(f"| {x['T']} | {x['test_items_per_stage']} | {x['parents_per_stage']} | {x['r_lost']} | "
                 f"{'>' + str(int(gains[-1] * 100)) if x['min_gain_pts'] is None else x['min_gain_pts']:} |")
    L += ['', '## All cells', '', '| T | items | gain | r | true F | null crit | E3 mean | E3 sd | power | own-gain est (sd) |',
          '|---|---|---|---|---|---|---|---|---|---|']
    for x in rows:
        L.append(f"| {x['T']} | {x['test_items_per_stage']} | {x['gain_pts']:.1f} | {x['r_lost']} | {x['true_F_pts']:.2f} | "
                 f"{x['null_crit975']:.2f} | {x['E3_mean']:.2f} | {x['E3_sd']:.2f} | {x['power']:.2f} | "
                 f"{x['own_gain_hat_mean']:.1f} ({x['own_gain_hat_sd']:.1f}) |")
    (out / 'gain_sim.md').write_text('\n'.join(L) + '\n')


if __name__ == '__main__':
    main()

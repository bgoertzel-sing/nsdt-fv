#!/usr/bin/env python3
"""N4B report numbers (order t-2026-12-26-nsdt-fv-n4b-pilot; docs/N_PLAN.md section 7a), recomputed from the committed
per-sample outcomes only.

  python3 -m nsdt_fv.n4b.n4b_report [--pod nsdt_fv/runs/N4B/pod] [--out nsdt_fv/runs/N4B] [--reps 10000] [--sim-reps 500]

Inputs (runs/N4B/pod, collected from the pod without repository text): outcomes.jsonl.gz (one row per sample: unit, item
hash, extraction, candidate hash, checker result, sorry, axioms), sets_public.json (item hash -> stage, set, ground truth
status), unit_times.json (wall minutes per unit), train_*.json. Writes runs/N4B/report.json and report_tables.md.

Solved sample (N_PLAN 7a item 4, the item rule): checker 'pass', no sorry warning, and axioms within {propext,
Classical.choice, Quot.sound} plus the axioms the item's own passing ground truth uses (lean4lean declares axioms and
has sorried lemmas that many of its proofs depend on); '--rule strict' gives N2/N3's strict rule (standard axioms only),
written to report_strict.json. A sample without a candidate, an unchecked candidate or a missing sample is a failure.
a(row, stage) = mean over the stage's gate items of the unbiased pass@4 from 8 samples, 1 - C(8-c,4)/C(8,4).
Main figure (7a item 4): the second stage's gain over the row just before it, per repository and their mean.
Interval: bootstrap over parent proofs (= items; whole proofs only) within each stage, the same draw for every row,
10,000 resamples, seed 20261226, percentile 95%.
"""
import argparse
import gzip
import json
import math
import os
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

PKG = Path(__file__).resolve().parents[1]
SEED = 20261226
STD = {'propext', 'Classical.choice', 'Quot.sound'}
L, F = 'lean4lean@n4b', 'FLT@n4b'
S = 'qwen3-1.7b'
U = {'base': f'{S}__base__r0', 'o1r1': f'{S}__order1__r1', 'o1r2': f'{S}__order1__r2',
     'o2r1': f'{S}__order2__r1', 'o2r2': f'{S}__order2__r2'}
ROWS = {'base': 'frozen base', 'o1r1': 'order 1 after lean4lean', 'o1r2': 'order 1 after lean4lean, FLT',
        'o2r1': 'order 2 after FLT', 'o2r2': 'order 2 after FLT, lean4lean'}
COMB = np.array([1 - math.comb(8 - c, 4) / math.comb(8, 4) for c in range(9)])
THRESH = 10.0


def solved(r, allowed=frozenset()):
    """N2/N3's strict rule; 'allowed' = further axioms permitted for this item (the item rule: those its own passing
    ground truth uses, N_PLAN 7a item 4)"""
    return (r.get('result') == 'pass' and not r.get('sorry') and r.get('axioms') is not None
            and set(r['axioms']) <= STD | set(allowed))


def load(pod):
    sets = json.loads((pod / 'sets_public.json').read_text())
    items = {x['h']: x for x in sets['items']}
    c = defaultdict(lambda: np.zeros(9, int))
    per = defaultdict(list)
    for l in gzip.open(pod / 'outcomes.jsonl.gz', 'rt'):
        r = json.loads(l)
        per[(r['unit'], r['h'])].append(r)
    return sets, items, per


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pod', default=str(PKG / 'runs' / 'N4B' / 'pod'))
    ap.add_argument('--out', default=str(PKG / 'runs' / 'N4B'))
    ap.add_argument('--reps', type=int, default=10000)
    ap.add_argument('--sim-reps', type=int, default=500)
    ap.add_argument('--rule', choices=('item', 'strict'), default='item')
    a = ap.parse_args()
    pod, out = Path(a.pod), Path(a.out)
    sets, items, per = load(pod)
    units = sorted({u for u, _ in per})
    missing = {k: v for k, v in U.items() if v not in units}
    assert not missing, ('units missing', missing)
    stages = [L, F]
    by_set = {st: {k: [h for h, x in items.items() if x['stage'] == st and x['set'] == k] for k in ('gate', 'trivial', 'excluded')}
              for st in stages}
    for st in stages:
        for k in by_set[st]:
            by_set[st][k].sort(key=lambda h: items[h]['gen_pos'])
    # per row, item: solved count c (of 8), any-solved, distinct candidates, samples without a candidate
    cnt, n_samp, onecand, nocand, incomplete = {}, {}, {}, {}, []
    for key, u in U.items():
        for h, it in items.items():
            rs = per.get((u, h), [])
            ks = Counter(r['k'] for r in rs)
            if len(rs) != 8 or len(ks) != 8:
                incomplete.append({'row': key, 'h': h, 'samples': len(rs)})
            allowed = frozenset(it.get('gt_axioms') or ()) if a.rule == 'item' else frozenset()
            c = min(8, sum(1 for r in rs if solved(r, allowed)))
            cnt[(key, h)] = c
            n_samp[(key, h)] = len(rs)
            cands = {r['cand'] for r in rs if r.get('cand')}
            onecand[(key, h)] = len(cands) == 1
            nocand[(key, h)] = sum(1 for r in rs if not r.get('cand')) + max(0, 8 - len(rs))

    def amat(ids):
        """rows x items matrix of unbiased pass@4 and of pass@8"""
        p4 = np.array([[COMB[cnt[(k, h)]] for h in ids] for k in U])
        p8 = np.array([[1.0 if cnt[(k, h)] > 0 else 0.0 for h in ids] for k in U])
        return p4, p8
    ridx = {k: i for i, k in enumerate(U)}
    rng = np.random.default_rng(SEED)
    mats = {}
    draws = {}
    for st in stages:
        ids = by_set[st]['gate']
        mats[st] = amat(ids)
        n = len(ids)
        draws[st] = rng.integers(0, n, size=(a.reps, n))

    def stat(fn):
        """fn(means) where means[st] = (p4 row means, p8 row means) -> point, (lo, hi)"""
        pt = fn({st: (mats[st][0].mean(1), mats[st][1].mean(1)) for st in stages})
        bs = []
        for b in range(a.reps):
            m = {}
            for st in stages:
                d = draws[st][b]
                m[st] = (mats[st][0][:, d].mean(1), mats[st][1][:, d].mean(1))
            bs.append(fn(m))
        bs = np.array(bs)
        return round(100 * float(pt), 2), [round(100 * float(np.percentile(bs, 2.5)), 2), round(100 * float(np.percentile(bs, 97.5)), 2)]

    def g(st, r1, r0, which=0):
        return lambda m: m[st][which][ridx[r1]] - m[st][which][ridx[r0]]
    res = {'n_gate': {st: len(by_set[st]['gate']) for st in stages}, 'n_trivial': {st: len(by_set[st]['trivial']) for st in stages},
           'n_excluded': {st: len(by_set[st]['excluded']) for st in stages}, 'reps': a.reps, 'seed': SEED,
           'incomplete_cells': incomplete, 'solved_rule': a.rule}
    gF = g(F, 'o1r2', 'o1r1')
    gL = g(L, 'o2r2', 'o2r1')
    main = {'FLT (order 1: after lean4lean -> after FLT)': stat(gF),
            'lean4lean (order 2: after FLT -> after lean4lean)': stat(gL),
            'mean': stat(lambda m: (gF(m) + gL(m)) / 2)}
    res['main_second_stage_gain_pass4'] = main
    lo, hi = main['mean'][1]
    res['reading'] = 'enough' if lo > THRESH else ('too little' if hi < THRESH else 'undecided')
    # accuracy matrix
    res['accuracy'] = {k: {st: {'pass4': round(100 * float(mats[st][0][ridx[k]].mean()), 2),
                                'pass8': round(100 * float(mats[st][1][ridx[k]].mean()), 2)} for st in stages} for k in U}
    # beside
    own = {'order 1 lean4lean (own row r1)': (L, 'o1r1'), 'order 1 FLT (own row r2)': (F, 'o1r2'),
           'order 2 FLT (own row r1)': (F, 'o2r1'), 'order 2 lean4lean (own row r2)': (L, 'o2r2')}
    res['own_vs_base'] = {k: {'pass8': stat(g(st, r, 'base', 1)), 'pass4': stat(g(st, r, 'base', 0))} for k, (st, r) in own.items()}
    res['first_stage_gain_pass4'] = {'lean4lean (order 1, base -> after lean4lean)': stat(g(L, 'o1r1', 'base')),
                                     'FLT (order 2, base -> after FLT)': stat(g(F, 'o2r1', 'base')),
                                     'mean': stat(lambda m: (g(L, 'o1r1', 'base')(m) + g(F, 'o2r1', 'base')(m)) / 2)}
    res['first_stage_after_second_pass4'] = {
        'lean4lean (order 1): after FLT minus after lean4lean': stat(g(L, 'o1r2', 'o1r1')),
        'FLT (order 2): after lean4lean minus after FLT': stat(g(F, 'o2r2', 'o2r1')),
        'note': 'one step, one training seed per order: no evidence about forgetting'}
    res['cross_stage_before_training_pass4'] = {'FLT after lean4lean minus base (order 1)': stat(g(F, 'o1r1', 'base')),
                                                'lean4lean after FLT minus base (order 2)': stat(g(L, 'o2r1', 'base'))}
    # share of items with one distinct candidate among 8, share of samples with no checkable theorem, per row and stage
    allids = {st: [h for h, x in items.items() if x['stage'] == st] for st in stages}
    res['one_distinct_candidate_share'] = {k: {st: round(float(np.mean([onecand[(k, h)] for h in allids[st]])), 3)
                                               for st in stages} for k in U}
    res['no_checkable_theorem_share'] = {k: {st: round(sum(nocand[(k, h)] for h in allids[st]) / (8 * len(allids[st])), 3)
                                             for st in stages} for k in U}
    # main figure without items whose ground truth fails the strict rule
    keep = {st: [i for i, h in enumerate(by_set[st]['gate']) if items[h]['gt'] == 'strict'] for st in stages}
    res['gate_items_gt_not_strict'] = {st: len(by_set[st]['gate']) - len(keep[st]) for st in stages}
    sav = dict(mats), dict(draws)
    for st in stages:
        mats[st] = (mats[st][0][:, keep[st]], mats[st][1][:, keep[st]])
        draws[st] = np.random.default_rng(SEED + 1).integers(0, len(keep[st]), size=(a.reps, len(keep[st])))
    res['main_without_gt_failures'] = {'n_gate': {st: len(keep[st]) for st in stages}, 'FLT': stat(gF), 'lean4lean': stat(gL),
                                       'mean': stat(lambda m: (gF(m) + gL(m)) / 2)}
    mats, draws = sav[0], sav[1]
    # trivial stratum (reported only)
    res['trivial_pass4'] = {k: {st: round(100 * float(np.mean([COMB[cnt[(k, h)]] for h in by_set[st]['trivial']])), 2)
                                if by_set[st]['trivial'] else None for st in stages} for k in U}
    # GPU hours from measured unit times
    ut = json.loads((pod / 'unit_times.json').read_text())
    n_items = len(items)
    n_train = sets['n_train']
    gen_min = {k: ut[u]['minutes'] for k, u in U.items()}
    tr = {u: v['minutes'] for u, v in ut.items() if u.endswith('__train')}
    s_base = gen_min['base'] * 60 / (8 * n_items)
    s_adp = np.mean([gen_min[k] for k in U if k != 'base']) * 60 / (8 * n_items)
    tr_items = {f'{S}__order1__s1-lean4lean__train': n_train[L], f'{S}__order1__s2-FLT__train': n_train[F],
                f'{S}__order2__s1-FLT__train': n_train[F], f'{S}__order2__s2-lean4lean__train': n_train[L]}
    s_tr = sum(tr[u] for u in tr_items) * 60 / sum(tr_items.values())
    st_json = json.loads((PKG / 'runs' / 'N4A' / 'stream.json').read_text())
    stream = st_json['stages'] if isinstance(st_json, dict) and 'stages' in st_json else st_json

    def full(stg):
        T = len(stg)
        test = [x['est_test'] for x in stg]
        wake = [x['est_wake'] for x in stg]
        base_h = sum(test) * 8 * s_base / 3600
        seed_h = 0.0
        for t in range(1, T + 1):
            seed_h += wake[t - 1] * s_tr / 3600
            seed_h += sum(test[:min(T, t + 1)]) * 8 * s_adp / 3600
        return {'T': T, 'stages': [x['stage'] for x in stg], 'base_row_h': round(base_h, 2),
                'per_seed_h': round(seed_h, 2), 'two_seeds_total_h': round(base_h + 2 * seed_h, 1)}
    res['gpu'] = {'measured_minutes': {k: round(v, 2) for k, v in gen_min.items()},
                  'training_minutes': {u: round(v, 2) for u, v in tr.items()},
                  'pilot_gpu_hours': round((sum(gen_min.values()) + sum(tr.values())) / 60, 2),
                  's_per_sample_base': round(s_base, 3), 's_per_sample_adapter': round(float(s_adp), 3),
                  's_per_training_item_2_epochs': round(s_tr, 3),
                  'full_stream': full(stream),
                  'full_stream_without_raft_EquiVM': full([x for x in stream if x['repo'] not in ('raft-lean-squad', 'EquiVM')]),
                  'design': 'N3 design: frozen base row on every test item; per seed for t = 1..T train stage t, then row t on '
                            'every stage j <= t + 1; 8 samples; trivial items included; est. obligations of runs/N4A/stream.json'}
    # what a full stream could detect at this gain (step A's simulation, n4a/gain_sim.py)
    res['detectable'] = detect([main['mean'][0], main['mean'][1][0], main['mean'][1][1]], a.sim_reps)
    out.mkdir(parents=True, exist_ok=True)
    sfx = '' if a.rule == 'item' else '_strict'
    (out / f'report{sfx}.json').write_text(json.dumps(res, indent=1))
    (out / f'report_tables{sfx}.md').write_text(tables(res))
    print(json.dumps({'main': main, 'reading': res['reading'], 'pilot_gpu_hours': res['gpu']['pilot_gpu_hours']}, indent=1))


def detect(gains_pts, reps):
    """n4a/gain_sim.py at the measured mean gain (point and interval ends): T = 10, 60 test items per stage (step A's
    design), shares lost r = 1, 0.5, 0.25: true F and the power of the one-sided 2.5% test."""
    if reps <= 0:
        return {'design': 'skipped (--sim-reps 0)', 'rows': []}
    import importlib.util
    spec = importlib.util.spec_from_file_location('gain_sim', PKG / 'n4a' / 'gain_sim.py')
    gs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gs)
    n3 = gs.n3
    rng = np.random.default_rng(SEED)
    tc3 = n3.c3_targets()
    prm = n3.fit(tc3)
    rates = [tc3['rate_by_stage'][j] for j in sorted(tc3['rate_by_stage'])]
    out = []
    T, n_items, n_par = 10, 60, 30
    mus = [n3.solve_mu(rates[j % len(rates)], prm['sigma'], prm['tau'], prm['c']) for j in range(T)]
    for gp in gains_pts:
        if gp <= 0:
            out.append({'gain_pts': gp, 'note': 'no positive gain: nothing to lose'})
            continue
        lam = gs.lam_for_gain(gp / 100, mus, prm['sigma'], prm['tau'], prm['c'])
        null, _ = gs.sim_E3(prm, mus, lam, 0.0, T, n_items, n_par, reps, rng)
        crit = float(np.quantile(null, 0.975))
        for r in (1.0, 0.5, 0.25):
            Fv = gs.true_F(lam, r, mus, prm['sigma'], prm['tau'], prm['c'], T) * 100
            alt, _ = gs.sim_E3(prm, mus, lam, r, T, n_items, n_par, reps, rng)
            out.append({'gain_pts': gp, 'r_lost': r, 'true_F_pts': round(Fv, 2), 'power': round(float(np.mean(alt > crit)), 3),
                        'F_at_least_5': Fv >= 5})
    return {'design': {'T': T, 'test_items_per_stage': n_items, 'parents_per_stage': n_par, 'reps': reps, 'seed': SEED},
            'rows': out}


def ci(x):
    return f"{x[0]:+.1f} [{x[1][0]:+.1f}, {x[1][1]:+.1f}]"


def tables(res):
    Lx = ['# N4B pilot tables (generated by nsdt_fv/n4b/n4b_report.py)', '',
          f"Gate items: lean4lean {res['n_gate'][L]}, FLT {res['n_gate'][F]} (trivial apart: {res['n_trivial'][L]}, "
          f"{res['n_trivial'][F]}; identical-proof exclusions: {res['n_excluded'][L]}, {res['n_excluded'][F]}). "
          f"Points of unbiased pass@4 from 8 samples; 95% percentile interval, bootstrap over items within stage "
          f"({res['reps']} resamples, seed {res['seed']}).", '',
          '## Main figure: gain of the second stage over the row just before it', '', '| repository | gain [95% CI] |', '|---|---|']
    for k, v in res['main_second_stage_gain_pass4'].items():
        Lx.append(f'| {k} | {ci(v)} |')
    Lx += ['', f"Reading (fixed in N_PLAN 7a): **{res['reading']}** (threshold 10 points on the mean's interval).", '',
           '## Accuracy matrix (pass@4 / pass@8, gate items)', '', '| row | lean4lean | FLT |', '|---|---|---|']
    for k, v in res['accuracy'].items():
        Lx.append(f"| {ROWS[k]} | {v[L]['pass4']:.1f} / {v[L]['pass8']:.1f} | {v[F]['pass4']:.1f} / {v[F]['pass8']:.1f} |")
    Lx += ['', '## Own stage against the frozen base', '', '| stage | pass@8 | pass@4 |', '|---|---|---|']
    for k, v in res['own_vs_base'].items():
        Lx.append(f"| {k} | {ci(v['pass8'])} | {ci(v['pass4'])} |")
    Lx += ['', '## First stage gain (base -> after the first stage; includes learning the answer format)', '', '| | pass@4 |', '|---|---|']
    for k, v in res['first_stage_gain_pass4'].items():
        Lx.append(f'| {k} | {ci(v)} |')
    Lx += ['', '## First stage after the second (no evidence about forgetting: one step, one seed)', '', '| | pass@4 |', '|---|---|']
    for k, v in res['first_stage_after_second_pass4'].items():
        if k != 'note':
            Lx.append(f'| {k} | {ci(v)} |')
    Lx += ['', '## Other stage before its training (row 1 minus base)', '', '| | pass@4 |', '|---|---|']
    for k, v in res['cross_stage_before_training_pass4'].items():
        Lx.append(f'| {k} | {ci(v)} |')
    Lx += ['', '## Per row: share of items with one distinct candidate among 8; share of samples without a checkable theorem', '',
           '| row | one distinct: lean4lean | FLT | no checkable theorem: lean4lean | FLT |', '|---|---|---|---|---|']
    for k in res['accuracy']:
        o, n = res['one_distinct_candidate_share'][k], res['no_checkable_theorem_share'][k]
        Lx.append(f"| {ROWS[k]} | {o[L]:.3f} | {o[F]:.3f} | {n[L]:.3f} | {n[F]:.3f} |")
    m = res['main_without_gt_failures']
    Lx += ['', f"## Main figure without items whose ground truth fails the strict rule (gate {m['n_gate'][L]} / {m['n_gate'][F]})", '',
           f"FLT {ci(m['FLT'])}; lean4lean {ci(m['lean4lean'])}; mean {ci(m['mean'])}", '',
           '## Trivial stratum (pass@4, reported only)', '', '| row | lean4lean | FLT |', '|---|---|---|']
    for k, v in res['trivial_pass4'].items():
        Lx.append(f"| {ROWS[k]} | {v[L] if v[L] is not None else '-'} | {v[F] if v[F] is not None else '-'} |")
    gp = res['gpu']
    Lx += ['', '## GPU hours', '', f"Pilot: {gp['pilot_gpu_hours']} GPU-hours (units: {gp['measured_minutes']}, training {gp['training_minutes']} minutes). "
           f"Rates: base {gp['s_per_sample_base']} s/sample, adapter rows {gp['s_per_sample_adapter']} s/sample, training "
           f"{gp['s_per_training_item_2_epochs']} s per item (2 epochs).", '', '| stream | T | base row h | per seed h | total, 2 seeds |', '|---|---|---|---|---|']
    for k in ('full_stream', 'full_stream_without_raft_EquiVM'):
        x = gp[k]
        Lx.append(f"| {k} | {x['T']} | {x['base_row_h']} | {x['per_seed_h']} | {x['two_seeds_total_h']} |")
    Lx += ['', "## What a full stream could detect at the measured gain (n4a/gain_sim.py; T 10, 60 test items per stage, 2 seeds)", '',
           '| own-stage gain (pts) | share lost r | true F | power |', '|---|---|---|---|']
    for x in res['detectable']['rows']:
        if 'r_lost' in x:
            Lx.append(f"| {x['gain_pts']:.1f} | {x['r_lost']} | {x['true_F_pts']:.2f} | {x['power']:.2f} |")
        else:
            Lx.append(f"| {x['gain_pts']:.1f} | - | - | {x['note']} |")
    return '\n'.join(Lx) + '\n'


if __name__ == '__main__':
    main()


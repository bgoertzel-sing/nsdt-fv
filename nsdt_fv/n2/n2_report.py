#!/usr/bin/env python3
"""N2 results from the committed per-sample outcomes (pop-os; docs/N_PLAN.md sections 2 and 2a).

  python3 nsdt_fv/n2/n2_report.py [--boot 10000] [--seed 20261223]   -> runs/N2/report.json, runs/N2/tables.md

Inputs (committed): runs/N2/outcomes.jsonl.gz (one row per generated sample: unit, id, k, extraction, check result,
sorry flag, axioms), runs/N2/sets.json (items per set and stage). Nothing else is read.
A sample is solved when its candidate passed the checker without a sorry warning and the checked theorem's axioms are
among propext, Classical.choice, Quot.sound (amendment 5); an item is solved by an arm when any of its samples is
(pass@8). G1 (amendment 1): pooled difference on the combined set (test_whole + test_finer) and the stage average
beside it; pass if both >= +10 points, fail if both below, mixed otherwise. Arms per estimator (amendment 3).
Intervals: paired bootstrap over parent proofs within stages, percentile 95% (amendment 6).
"""
import argparse
import gzip
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

RUNS = Path(__file__).resolve().parent.parent / 'runs' / 'N2'
STD = {'propext', 'Classical.choice', 'Quot.sound'}
ARMS = {'B0': 'qwen3-1.7b__B0__curated', 'B1': 'qwen3-1.7b__B1__retrieved', 'B6c': 'qwen3-1.7b__B6__curated',
        'B6r': 'qwen3-1.7b__B6__retrieved'}
THRESH = 0.10


def parent(i):
    return i.split('#')[0]


def solved_sample(r, rule='strict'):
    if r.get('result') != 'pass' or r.get('sorry'):
        return False
    if rule == 'checker_only':
        return True
    ax = r.get('axioms')
    return ax is not None and set(ax) <= STD


def load(rule='strict'):
    sets = json.loads((RUNS / 'sets.json').read_text())
    S = {k: {s: v for s, v in d['ids'].items()} for k, d in sets['sets'].items()}
    per = defaultdict(lambda: defaultdict(list))
    rows = []
    for l in gzip.open(RUNS / 'outcomes.jsonl.gz', 'rt'):
        r = json.loads(l)
        rows.append(r)
        per[r['unit']][r['id']].append(solved_sample(r, rule))
    return sets['stages'], S, per, rows


def clusters(ids_by_stage):
    """stage -> list of (parent, [ids])"""
    out = {}
    for s, ids in ids_by_stage.items():
        g = defaultdict(list)
        for i in ids:
            g[parent(i)].append(i)
        if g:
            out[s] = sorted(g.items())
    return out


def stat(cl, val, how):
    """val: id -> number (difference or rate). how: 'pooled' or 'stage'."""
    if how == 'pooled':
        n = sum(len(ids) for v in cl.values() for _, ids in v)
        return sum(val[i] for v in cl.values() for _, ids in v for i in ids) / n
    r = []
    for v in cl.values():
        n = sum(len(ids) for _, ids in v)
        r.append(sum(val[i] for _, ids in v for i in ids) / n)
    return sum(r) / len(r)


def boot(cl, val, how, B, seed):
    rng = random.Random(seed)
    pt = stat(cl, val, how)
    vals = []
    for _ in range(B):
        res = {s: [v[rng.randrange(len(v))] for _ in v] for s, v in cl.items()}
        vals.append(stat(res, val, how))
    vals.sort()
    return {'point': round(pt, 4), 'ci95': [round(vals[int(0.025 * B)], 4), round(vals[int(0.975 * B) - 1], 4)],
            'items': sum(len(ids) for v in cl.values() for _, ids in v),
            'parents': sum(len(v) for v in cl.values()), 'stages': len(cl)}


def icc(cl, val):
    """one-way ANOVA ICC over parents with >= 2 items"""
    groups = [[val[i] for i in ids] for v in cl.values() for _, ids in v if len(ids) >= 2]
    k = len(groups)
    N = sum(len(g) for g in groups)
    if k < 2:
        return None
    grand = sum(sum(g) for g in groups) / N
    ssb = sum(len(g) * (sum(g) / len(g) - grand) ** 2 for g in groups)
    ssw = sum((x - sum(g) / len(g)) ** 2 for g in groups for x in g)
    msb, msw = ssb / (k - 1), ssw / (N - k)
    n0 = (N - sum(len(g) ** 2 for g in groups) / N) / (k - 1)
    den = msb + (n0 - 1) * msw
    return {'icc': round((msb - msw) / den, 4) if den > 0 else None, 'parents': k, 'items': N, 'n0': round(n0, 3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--boot', type=int, default=10000)
    ap.add_argument('--seed', type=int, default=20261223)
    ap.add_argument('--rule', default='strict', choices=['strict', 'checker_only'])
    ap.add_argument('--out', default='report')
    a = ap.parse_args()
    stages, S, per, rows = load(a.rule)
    sets_of = {k: {s: list(v) for s, v in S[k].items()} for k in ('test_whole', 'test_finer', 'test_whole_trivial',
                                                                  'test_finer_trivial')}
    comb = {s: sets_of['test_whole'][s] + sets_of['test_finer'][s] for s in stages}
    all_test = [i for k in sets_of.values() for v in k.values() for i in v]
    # pass@8 per arm and item; missing cells
    p8, missing = {}, []
    for arm, u in ARMS.items():
        p8[arm] = {}
        for i in all_test:
            v = per[u].get(i, [])
            p8[arm][i] = int(any(v))
            if len(v) < 8:
                missing.append({'arm': arm, 'id': i, 'samples': len(v), 'cause': 'fewer than 8 samples generated'})
    unchecked = Counter((r['unit'], r['result']) for r in rows if r.get('result') in ('unchecked',))
    cl = clusters(comb)
    B, seed = a.boot, a.seed
    rep = {'rule': a.rule, 'boot': B, 'seed': seed, 'threshold': THRESH}

    def rate(arm, c, how):
        return stat(c, p8[arm], how)

    g1 = {}
    for how in ('pooled', 'stage'):
        b6 = max(('B6c', 'B6r'), key=lambda x: rate(x, cl, how))
        fr = max(('B0', 'B1'), key=lambda x: rate(x, cl, how))
        d = {i: p8[b6][i] - p8[fr][i] for v in comb.values() for i in v}
        g1[how] = dict(boot(cl, d, how, B, seed), b6_arm=b6, frozen_arm=fr,
                       b6_rate=round(rate(b6, cl, how), 4), frozen_rate=round(rate(fr, cl, how), 4))
    ps, ss = g1['pooled']['point'] >= THRESH, g1['stage']['point'] >= THRESH
    rep['g1'] = dict(g1, decision='pass' if ps and ss else ('fail' if not ps and not ss else 'mixed'))
    b6, fr = g1['pooled']['b6_arm'], g1['pooled']['frozen_arm']
    # breakdowns with the pooled gate's arms
    bd = {}

    def diff(x, y):
        return {i: p8[x][i] - p8[y][i] for i in all_test}

    D = diff(b6, fr)
    for name, ids in (('whole_only', {s: sets_of['test_whole'][s] for s in stages}),
                      ('finer_only', {s: sets_of['test_finer'][s] for s in stages}),
                      ('trivial_whole', {s: sets_of['test_whole_trivial'][s] for s in stages}),
                      ('trivial_finer', {s: sets_of['test_finer_trivial'][s] for s in stages}),
                      ('trivial_both', {s: sets_of['test_whole_trivial'][s] + sets_of['test_finer_trivial'][s]
                                        for s in stages})):
        c = clusters(ids)
        if c:
            bd[name] = {'pooled': boot(c, D, 'pooled', B, seed), 'stage_average': boot(c, D, 'stage', B, seed)}
    for s in stages:
        c = clusters({s: comb[s]})
        bd[f'stage:{s}'] = {'pooled': boot(c, D, 'pooled', B, seed)}
    for m in ('B6c', 'B6r'):
        for f in ('B0', 'B1'):
            bd[f'{m}-{f}'] = {'pooled': boot(cl, diff(m, f), 'pooled', B, seed),
                              'stage_average': boot(cl, diff(m, f), 'stage', B, seed)}
    rep['breakdowns'] = bd
    rates = {}
    for arm in ARMS:
        rates[arm] = {}
        for name, ids in (('combined', comb), ('whole', {s: sets_of['test_whole'][s] for s in stages}),
                          ('finer', {s: sets_of['test_finer'][s] for s in stages}),
                          ('trivial_whole', {s: sets_of['test_whole_trivial'][s] for s in stages}),
                          ('trivial_finer', {s: sets_of['test_finer_trivial'][s] for s in stages})):
            c = clusters(ids)
            if c:
                rates[arm][name] = boot(c, p8[arm], 'pooled', B, seed)
        rates[arm]['per_stage'] = {s: round(sum(p8[arm][i] for i in comb[s]) / len(comb[s]), 4) for s in stages if comb[s]}
    rep['rates'] = rates
    # A5: correlation between items of one proof; finer frozen solve rate
    rep['a5'] = {'icc_frozen': icc(cl, p8[fr]), 'icc_b6': icc(cl, p8[b6]), 'icc_difference': icc(cl, D),
                 'finer_frozen_pass8': rates[fr]['finer'], 'whole_frozen_pass8': rates[fr]['whole'],
                 'n1_assumptions': {'rho': [0, 0.3, 0.6], 'finer_frozen_rate': [0.075, 0.20, 0.35],
                                    'parents_combined': 583},
                 'parents_combined_measured': sum(len(v) for v in cl.values())}
    # bookkeeping
    by_unit = defaultdict(Counter)
    for r in rows:
        u = r['unit']
        by_unit[u]['samples'] += 1
        by_unit[u]['extract:' + str(r['extract'])] += 1
        by_unit[u]['finish:' + str(r['finish'])] += 1
        by_unit[u]['result:' + str(r.get('result'))] += 1
        if r.get('result') == 'pass' and not r.get('sorry'):
            ax = r.get('axioms')
            if ax is None:
                by_unit[u]['pass_axioms_unknown'] += 1
            elif not set(ax) <= STD:
                by_unit[u]['pass_dropped_nonstandard_axiom'] += 1
                for x in sorted(set(ax) - STD):
                    by_unit[u]['axiom:' + x] += 1
        if r.get('sorry'):
            by_unit[u]['sorry_warning'] += 1
    rep['units'] = {u: dict(sorted(c.items())) for u, c in by_unit.items()}
    rep['missing_cells'] = {'n': len(missing), 'cells': missing[:200], 'unchecked_samples': {f'{u}:{k}': n for (u, k), n in unchecked.items()}}
    if missing:   # effect of dropping the missing items instead of counting them as failures
        drop = {m['id'] for m in missing}
        c2 = clusters({s: [i for i in comb[s] if i not in drop] for s in stages})
        dd = {i: p8[b6][i] - p8[fr][i] for v in comb.values() for i in v}
        rep['missing_cells']['g1_pooled_without_missing'] = boot(c2, dd, 'pooled', B, seed)
        rep['missing_cells']['g1_stage_without_missing'] = boot(c2, dd, 'stage', B, seed)
    (RUNS / f'{a.out}.json').write_text(json.dumps(rep, indent=1))
    print(json.dumps({'g1': rep['g1'], 'a5': rep['a5']}, indent=1))


if __name__ == '__main__':
    main()

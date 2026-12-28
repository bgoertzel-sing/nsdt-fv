#!/usr/bin/env python3
"""N4C report numbers (order t-2026-12-26-nsdt-fv-n4c-pilot-8b; docs/N_PLAN.md section 7b), recomputed from the committed
per-sample outcomes only.

  python3 -m nsdt_fv.n4c.n4c_report [--reps 10000] [--sim-reps 500] [--price 2.09]

1. N4B's report code (nsdt_fv/n4b/n4b_report.py), unchanged, run on the 8B outcomes (runs/N4C/pod): only the unit
   prefix differs (qwen3-8b). Writes runs/N4C/report.json, report_tables.md (item rule) and report_strict.json,
   report_tables_strict.md (strict rule): main figure, reading by 7a's rule, and every table of N4B.
2. N4B's unchecked-sample bound (n4b_unchecked.py, unchanged) on the 8B outcomes: runs/N4C/unchecked.json.
3. 8B against 1.7B (secondary): both models' per-item solved counts under the same rule, the same bootstrap draw over items
   within stage for both (paired by item), 10,000 resamples, seed 20261226; 8B, 1.7B and 8B minus 1.7B with 95%
   percentile intervals for every figure of N4B's tables. The 1.7B values are recomputed here from runs/N4B/pod and
   checked against the committed runs/N4B/report.json.
4. Transfer before own training (7b item 7): per repository, the gain over the frozen base after training only on the
   other repository, the gain after its own stage, and the share of the second already given by the first.
5. Cost (7b item 8): 8B pilot GPU-hours and the full 8B stream from n4b_report's 'gpu' section, in dollars at --price.
6. N4B's other figures, each beside the 1.7B figure (7b item 7): share of items with one distinct candidate among 8 and
   share of samples without a checkable theorem (per row and stage, all items; descriptive, as in N4B), the main figure
   without the gate items whose ground truth fails the strict rule (paired bootstrap like 3, but with N4B's draw for this
   subset, seed 20261227), and the trivial stratum (pass@4, reported only). The 1.7B values are checked against
   runs/N4B/report*.json. Each 8B minus 1.7B difference in these tables is paired by item with a 95% percentile
   interval (bootstrap over items within stage, one draw for both models: seed 20261228 over all items for the two
   shares, seed 20261229 over the trivial items) and marked secondary (review 2).
Writes runs/N4C/compare.json, compare_tables.md and compare_tables_strict.md.
"""
import argparse
import contextlib
import gzip
import io
import json
import re
import sys
from collections import defaultdict

import numpy as np

from nsdt_fv.n4b import n4b_report as R
from nsdt_fv.n4b import n4b_unchecked as UC

PKG = R.PKG
S17, S8 = 'qwen3-1.7b', 'qwen3-8b'
U17 = dict(R.U)
U8 = {k: v.replace(S17, S8) for k, v in U17.items()}
L, F = R.L, R.F
STAGES = [L, F]
N4B = PKG / 'runs' / 'N4B'
N4C = PKG / 'runs' / 'N4C'
MAINKEY = {'FLT': 'FLT (order 1: after lean4lean -> after FLT)',
           'lean4lean': 'lean4lean (order 2: after FLT -> after lean4lean)', 'mean': 'mean'}


@contextlib.contextmanager
def slug(s):
    """run N4B's report code for the units of model slug s (only S and U change)"""
    old = R.S, R.U
    R.S, R.U = s, {k: v.replace(S17, s) for k, v in U17.items()}
    try:
        yield
    finally:
        R.S, R.U = old


def run_main(fn, argv):
    old = sys.argv
    sys.argv = argv
    try:
        fn()
    finally:
        sys.argv = old


def counts(pod, units, rule):
    sets = json.loads((pod / 'sets_public.json').read_text())
    items = {x['h']: x for x in sets['items']}
    per = defaultdict(list)
    for line in gzip.open(pod / 'outcomes.jsonl.gz', 'rt'):
        r = json.loads(line)
        per[(r['unit'], r['h'])].append(r)
    cnt = {}
    for key, u in units.items():
        for h, it in items.items():
            allowed = frozenset(it.get('gt_axioms') or ()) if rule == 'item' else frozenset()
            cnt[(key, h)] = min(8, sum(1 for r in per.get((u, h), []) if R.solved(r, allowed)))
    return sets, items, cnt


def cand_info(pod, units):
    """per (row, item): one distinct candidate among the samples; samples without a candidate (+ missing ones), as in
    n4b_report"""
    per = defaultdict(list)
    for line in gzip.open(pod / 'outcomes.jsonl.gz', 'rt'):
        r = json.loads(line)
        per[(r['unit'], r['h'])].append(r)
    items = [x['h'] for x in json.loads((pod / 'sets_public.json').read_text())['items']]
    one, no = {}, {}
    for key, u in units.items():
        for h in items:
            rs = per.get((u, h), [])
            one[(key, h)] = len({r['cand'] for r in rs if r.get('cand')}) == 1
            no[(key, h)] = sum(1 for r in rs if not r.get('cand')) + max(0, 8 - len(rs))
    return one, no


def compare(rule, reps):
    sets, items, c8 = counts(N4C / 'pod', U8, rule)
    sets17, _, c17 = counts(N4B / 'pod', U17, rule)
    assert sets['items'] == sets17['items'], 'the two pilots must use the same items and sets'
    by = {st: sorted([h for h, x in items.items() if x['stage'] == st and x['set'] == 'gate'],
                     key=lambda h: items[h]['gen_pos']) for st in STAGES}
    keys = list(U17)
    ridx = {k: i for i, k in enumerate(keys)}

    def mats(cnt):
        return {st: (np.array([[R.COMB[cnt[(k, h)]] for h in by[st]] for k in keys]),
                     np.array([[1.0 if cnt[(k, h)] > 0 else 0.0 for h in by[st]] for k in keys])) for st in STAGES}
    M = {'8b': mats(c8), '1.7b': mats(c17)}
    rng = np.random.default_rng(R.SEED)
    draws = {st: rng.integers(0, len(by[st]), size=(reps, len(by[st]))) for st in STAGES}

    def means(m, d=None):
        if d is None:
            return {st: (m[st][0].mean(1), m[st][1].mean(1)) for st in STAGES}
        return {st: (m[st][0][:, d[st]].mean(1), m[st][1][:, d[st]].mean(1)) for st in STAGES}

    def boot(fn, k, MM=None, dd=None):
        MM, dd = MM or M, dd or draws
        return np.array([fn(means(MM[k], {s: dd[s][b] for s in STAGES})) for b in range(reps)])

    def civ(pt, x):
        return [round(100 * pt, 2), [round(100 * float(np.percentile(x, 2.5)), 2), round(100 * float(np.percentile(x, 97.5)), 2)]]

    def stat(fn, MM=None, dd=None):
        """fn(means) -> value; 8B, 1.7B and their difference, each with a 95% percentile interval, one shared draw"""
        MM = MM or M
        pts = {k: float(fn(means(MM[k]))) for k in MM}
        bs = {k: boot(fn, k, MM, dd) for k in MM}
        return {'8b': civ(pts['8b'], bs['8b']), '1.7b': civ(pts['1.7b'], bs['1.7b']),
                '8b_minus_1.7b': civ(pts['8b'] - pts['1.7b'], bs['8b'] - bs['1.7b'])}

    def g(st, r1, r0, w=0):
        return lambda m: m[st][w][ridx[r1]] - m[st][w][ridx[r0]]

    def a(st, r, w=0):
        return lambda m: m[st][w][ridx[r]]
    gF, gL = g(F, 'o1r2', 'o1r1'), g(L, 'o2r2', 'o2r1')
    out = {'rule': rule, 'reps': reps, 'seed': R.SEED, 'paired': 'same items, same bootstrap draw for both models',
           'marked': 'secondary (7b item 7): differences between models are not the main figure'}
    out['main_second_stage_gain_pass4'] = {'FLT': stat(gF), 'lean4lean': stat(gL), 'mean': stat(lambda m: (gF(m) + gL(m)) / 2)}
    out['accuracy_pass4'] = {k: {st: stat(a(st, k)) for st in STAGES} for k in keys}
    out['accuracy_pass8'] = {k: {st: stat(a(st, k, 1)) for st in STAGES} for k in keys}
    own = {'order 1 lean4lean (r1)': (L, 'o1r1'), 'order 1 FLT (r2)': (F, 'o1r2'),
           'order 2 FLT (r1)': (F, 'o2r1'), 'order 2 lean4lean (r2)': (L, 'o2r2')}
    out['own_vs_base'] = {k: {'pass8': stat(g(st, r, 'base', 1)), 'pass4': stat(g(st, r, 'base'))} for k, (st, r) in own.items()}
    out['first_stage_gain_pass4'] = {'lean4lean (order 1)': stat(g(L, 'o1r1', 'base')), 'FLT (order 2)': stat(g(F, 'o2r1', 'base'))}
    out['first_stage_after_second_pass4'] = {'lean4lean (order 1)': stat(g(L, 'o1r2', 'o1r1')),
                                             'FLT (order 2)': stat(g(F, 'o2r2', 'o2r1'))}
    tr = {}
    for name, st, r_other, r_own in (('FLT (order 1)', F, 'o1r1', 'o1r2'), ('lean4lean (order 2)', L, 'o2r1', 'o2r2')):
        t, o = g(st, r_other, 'base'), g(st, r_own, 'base')
        d = {'after_other_only_minus_base': stat(t), 'after_own_stage_minus_base': stat(o)}
        for k in M:      # share of the own-stage gain already there after the other stage only
            pt_t, pt_o = float(t(means(M[k]))), float(o(means(M[k])))
            bt, bo = boot(t, k), boot(o, k)
            if np.percentile(bo, 2.5) > 0:
                with np.errstate(divide='ignore', invalid='ignore'):
                    sh = bt / bo
                d[f'share_{k}'] = [round(pt_t / pt_o, 3),
                                   [round(float(np.percentile(sh, 2.5)), 3), round(float(np.percentile(sh, 97.5)), 3)]]
            else:
                d[f'share_{k}'] = 'not defined: the own-stage gain over the base is not above 0 at 95%'
        tr[name] = d
    out['transfer_before_own_training_pass4'] = tr
    # N4B's other figures beside the 1.7B figure (7b item 7)
    allids = {st: [h for h, x in items.items() if x['stage'] == st] for st in STAGES}
    info = {'8b': cand_info(N4C / 'pod', U8), '1.7b': cand_info(N4B / 'pod', U17)}

    def beside(f, vec, ids, seed, nd):
        """f(model) -> {row: {stage: value}}: each model's point, computed as in N4B (so the 1.7B side equals N4B's
        committed value). vec(model, row, h) -> the item's contribution to that figure, in its units (the figure is
        the mean over the items ids[stage]). 8B minus 1.7B: point from the unrounded means and a 95% percentile interval,
        paired by item: bootstrap over items within stage, reps resamples, one draw (seed) shared by both models."""
        v = {k: f(k) for k in M}
        rng = np.random.default_rng(seed)
        dd = {st: rng.integers(0, len(ids[st]), size=(reps, len(ids[st]))) if ids[st] else None for st in STAGES}

        def diff(r, st):
            if not ids[st]:
                return None
            x = {k: np.array([float(vec(k, r, h)) for h in ids[st]]) for k in M}
            pt = x['8b'].mean() - x['1.7b'].mean()
            bs = x['8b'][dd[st]].mean(1) - x['1.7b'][dd[st]].mean(1)
            return [round(float(pt), nd), [round(float(np.percentile(bs, 2.5)), nd), round(float(np.percentile(bs, 97.5)), nd)]]
        return {r: {st: {'8b': v['8b'][r][st], '1.7b': v['1.7b'][r][st], '8b_minus_1.7b': diff(r, st)}
                    for st in STAGES} for r in keys}
    out['one_distinct_candidate_share'] = beside(lambda k: {r: {st: round(float(np.mean([info[k][0][(r, h)] for h in allids[st]])), 3)
                                                                for st in STAGES} for r in keys},
                                                 lambda k, r, h: info[k][0][(r, h)], allids, R.SEED + 2, 3)
    out['no_checkable_theorem_share'] = beside(lambda k: {r: {st: round(sum(info[k][1][(r, h)] for h in allids[st]) / (8 * len(allids[st])), 3)
                                                              for st in STAGES} for r in keys},
                                               lambda k, r, h: info[k][1][(r, h)] / 8, allids, R.SEED + 2, 3)
    cc = {'8b': c8, '1.7b': c17}
    triv = {st: sorted([h for h, x in items.items() if x['stage'] == st and x['set'] == 'trivial'],
                       key=lambda h: items[h]['gen_pos']) for st in STAGES}
    out['trivial_pass4'] = beside(lambda k: {r: {st: round(100 * float(np.mean([R.COMB[cc[k][(r, h)]] for h in triv[st]])), 2)
                                                 if triv[st] else None for st in STAGES} for r in keys},
                                  lambda k, r, h: 100 * R.COMB[cc[k][(r, h)]], triv, R.SEED + 3, 2)
    out['secondary_differences_of_other_figures'] = (
        '8b_minus_1.7b of one_distinct_candidate_share, no_checkable_theorem_share and trivial_pass4: paired by item, '
        f'95% percentile interval, bootstrap over items within stage, {reps} resamples, one draw shared by both models '
        f'(seed {R.SEED + 2} over all items for the two shares, seed {R.SEED + 3} over the trivial items); secondary '
        '(7b item 7). The per-model shares stay descriptive points, as in N4B.')
    keep = {st: [i for i, h in enumerate(by[st]) if items[h]['gt'] == 'strict'] for st in STAGES}
    MK = {k: {st: (M[k][st][0][:, keep[st]], M[k][st][1][:, keep[st]]) for st in STAGES} for k in M}
    dk = {st: np.random.default_rng(R.SEED + 1).integers(0, len(keep[st]), size=(reps, len(keep[st]))) for st in STAGES}
    out['main_without_gt_failures_pass4'] = {'n_gate': {st: len(keep[st]) for st in STAGES}, 'FLT': stat(gF, MK, dk),
                                             'lean4lean': stat(gL, MK, dk), 'mean': stat(lambda m: (gF(m) + gL(m)) / 2, MK, dk)}
    return out


def ci(x):
    return f"{x[0]:+.1f} [{x[1][0]:+.1f}, {x[1][1]:+.1f}]"


def share(v):
    return v if isinstance(v, str) else f"{v[0]:.2f} [{v[1][0]:.2f}, {v[1][1]:.2f}]"


def tables(cmp_, rep, cost):
    T = ['# N4C: Qwen3-8B beside Qwen3-1.7B (generated by nsdt_fv/n4c/n4c_report.py)', '',
         f"Rule: {cmp_['rule']}. Points of unbiased pass@4 (pass@8 where marked) on the gate items; 95% percentile intervals, "
         f"bootstrap over items within stage, {cmp_['reps']} resamples, seed {cmp_['seed']}, the same draw for both models. "
         'The 8B minus 1.7B column is **secondary** (paired by item).', '',
         '## Main figure: gain of the second stage over the row just before it', '',
         '| repository | 8B | 1.7B | 8B minus 1.7B (secondary) |', '|---|---|---|---|']
    for k, v in cmp_['main_second_stage_gain_pass4'].items():
        T.append(f"| {k} | {ci(v['8b'])} | {ci(v['1.7b'])} | {ci(v['8b_minus_1.7b'])} |")
    T += ['', f"Reading by 7a's rule (8B): **{rep['reading']}**.", '']
    for m in ('pass4', 'pass8'):
        T += [f'## Accuracy ({m})', '', '| row | stage | 8B | 1.7B | 8B minus 1.7B |', '|---|---|---|---|---|']
        for k, v in cmp_[f'accuracy_{m}'].items():
            for st, x in v.items():
                T.append(f"| {R.ROWS[k]} | {st.split('@')[0]} | {ci(x['8b'])} | {ci(x['1.7b'])} | {ci(x['8b_minus_1.7b'])} |")
        T.append('')
    T += ['## Own stage against the frozen base', '', '| stage | measure | 8B | 1.7B | 8B minus 1.7B |', '|---|---|---|---|---|']
    for k, v in cmp_['own_vs_base'].items():
        for m in ('pass8', 'pass4'):
            x = v[m]
            T.append(f"| {k} | {m} | {ci(x['8b'])} | {ci(x['1.7b'])} | {ci(x['8b_minus_1.7b'])} |")
    for title, key in (('First stage gain (base -> after the first stage)', 'first_stage_gain_pass4'),
                       ('First stage after the second (no evidence about forgetting: one step, one seed)',
                        'first_stage_after_second_pass4')):
        T += ['', f'## {title}', '', '| | 8B | 1.7B | 8B minus 1.7B |', '|---|---|---|---|']
        for k, x in cmp_[key].items():
            T.append(f"| {k} | {ci(x['8b'])} | {ci(x['1.7b'])} | {ci(x['8b_minus_1.7b'])} |")
    T += ['', '## Transfer before own training (gain over the frozen base after training only on the other repository)', '',
          '| repository | other only - base: 8B | 1.7B | own stage - base: 8B | 1.7B | share already there: 8B | 1.7B |',
          '|---|---|---|---|---|---|---|']
    for k, d in cmp_['transfer_before_own_training_pass4'].items():
        T.append(f"| {k} | {ci(d['after_other_only_minus_base']['8b'])} | {ci(d['after_other_only_minus_base']['1.7b'])} | "
                 f"{ci(d['after_own_stage_minus_base']['8b'])} | {ci(d['after_own_stage_minus_base']['1.7b'])} | "
                 f"{share(d['share_8b'])} | {share(d['share_1.7b'])} |")
    for title, key, fmt in (('Share of items with one distinct candidate among 8 (all items; descriptive)',
                             'one_distinct_candidate_share', '{:.3f}'),
                            ('Share of samples without a checkable theorem (all items; descriptive)',
                             'no_checkable_theorem_share', '{:.3f}'),
                            ('Trivial stratum, pass@4 (reported only)', 'trivial_pass4', '{:.2f}')):
        T += ['', f'## {title}', '', '| row | stage | 8B | 1.7B | 8B minus 1.7B (secondary, paired by item, 95% interval) |',
              '|---|---|---|---|---|']
        for r, v in cmp_[key].items():
            for st, x in v.items():
                cells = ['-' if x[c] is None else fmt.format(x[c]) for c in ('8b', '1.7b')]
                y, sf = x['8b_minus_1.7b'], '{:+' + fmt[2:]
                d = '-' if y is None else f"{sf.format(y[0])} [{sf.format(y[1][0])}, {sf.format(y[1][1])}]"
                T.append(f"| {R.ROWS[r]} | {st.split('@')[0]} | {cells[0]} | {cells[1]} | {d} |")
    m = cmp_['main_without_gt_failures_pass4']
    T += ['', f"## Main figure without the gate items whose ground truth fails the strict rule (gate {m['n_gate'][L]} / "
          f"{m['n_gate'][F]}; N4B's draw for this subset, the same for both models)", '',
          '| repository | 8B | 1.7B | 8B minus 1.7B (secondary) |', '|---|---|---|---|']
    for k in ('FLT', 'lean4lean', 'mean'):
        T.append(f"| {k} | {ci(m[k]['8b'])} | {ci(m[k]['1.7b'])} | {ci(m[k]['8b_minus_1.7b'])} |")
    T += ['', '## Cost of the 8B stream at the measured times', '',
          f"Price used: USD {cost['price_per_gpu_hour']:.2f} per GPU-hour ({cost['price_source']}). {cost['note']}.", '',
          '| | GPU-hours | USD |', '|---|---|---|']
    for k, v in cost['rows'].items():
        T.append(f"| {k} | {v['hours']} | {v['dollars']} |")
    return '\n'.join(T) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reps', type=int, default=10000)
    ap.add_argument('--sim-reps', type=int, default=500)
    ap.add_argument('--price', type=float, default=2.09)
    ap.add_argument('--price-source', default='Runpod on-demand A100 80GB, see reports/N4C.md')   # no pod id, address or port
    ap.add_argument('--skip-base-reports', action='store_true', help='reuse runs/N4C/report*.json and unchecked.json')
    a = ap.parse_args()
    assert not re.search(r'\bpod\s+[a-z0-9]{8,}\b|\d+\.\d+\.\d+\.\d+|:\d{2,5}\b', a.price_source), \
        'the price source must not name the pod id, an address or a port'
    pod = N4C / 'pod'
    if not a.skip_base_reports:
        with slug(S8), contextlib.redirect_stdout(io.StringIO()):
            run_main(R.main, ['n4b_report', '--pod', str(pod), '--out', str(N4C), '--reps', str(a.reps),
                              '--sim-reps', str(a.sim_reps)])
            run_main(R.main, ['n4b_report', '--pod', str(pod), '--out', str(N4C), '--reps', str(a.reps),
                              '--sim-reps', '0', '--rule', 'strict'])
            run_main(UC.main, ['n4b_unchecked', '--pod', str(pod), '--out', str(N4C), '--reps', str(a.reps)])
        for f in ('report_tables.md', 'report_tables_strict.md'):
            p = N4C / f
            p.write_text(p.read_text().replace(
                '# N4B pilot tables (generated by nsdt_fv/n4b/n4b_report.py)',
                '# N4C pilot tables, Qwen3-8B (generated by nsdt_fv/n4b/n4b_report.py through nsdt_fv/n4c/n4c_report.py)'))
    rep = json.loads((N4C / 'report.json').read_text())
    res = {}
    for rule in ('item', 'strict'):
        c = compare(rule, a.reps)
        committed = json.loads((N4B / ('report.json' if rule == 'item' else 'report_strict.json')).read_text())
        for k, v in c['main_second_stage_gain_pass4'].items():    # the 1.7B side reproduces N4B's committed figures
            want = committed['main_second_stage_gain_pass4'][MAINKEY[k]]
            assert v['1.7b'][0] == want[0], ('1.7B point differs', rule, k)
            if a.reps == committed['reps']:
                assert v['1.7b'] == want, ('1.7B interval differs', rule, k)
        for key in ('one_distinct_candidate_share', 'no_checkable_theorem_share', 'trivial_pass4'):
            for r, v in c[key].items():
                for st, x in v.items():
                    assert x['1.7b'] == committed[key][r][st], ('1.7B value differs', rule, key, r, st)
        for k in ('FLT', 'lean4lean', 'mean'):
            want = committed['main_without_gt_failures'][k]
            got = c['main_without_gt_failures_pass4'][k]['1.7b']
            assert got[0] == want[0] and (a.reps != committed['reps'] or got == want), ('1.7B subset figure differs', rule, k)
        res[rule] = c
    gp = rep['gpu']
    rows = {'8B pilot as run (training + generation units)': gp['pilot_gpu_hours'],
            'full 8B stream (T=%d, 2 seeds)' % gp['full_stream']['T']: gp['full_stream']['two_seeds_total_h'],
            'full 8B stream without raft-lean-squad and EquiVM (T=%d, 2 seeds)' % gp['full_stream_without_raft_EquiVM']['T']:
                gp['full_stream_without_raft_EquiVM']['two_seeds_total_h']}
    cost = {'price_per_gpu_hour': a.price, 'price_source': a.price_source,
            'rows': {k: {'hours': v, 'dollars': round(v * a.price, 2)} for k, v in rows.items()},
            'note': 'GPU-hours from the measured 8B unit times; setup, idle and copying time on a rented pod come on top '
                    '(pod log)'}
    res['cost'] = cost
    (N4C / 'compare.json').write_text(json.dumps(res, indent=1) + '\n')
    (N4C / 'compare_tables.md').write_text(tables(res['item'], rep, cost))
    (N4C / 'compare_tables_strict.md').write_text(tables(res['strict'], json.loads((N4C / 'report_strict.json').read_text()), cost))
    print(json.dumps({'main_8b': rep['main_second_stage_gain_pass4'], 'reading': rep['reading'],
                      'diff_mean': res['item']['main_second_stage_gain_pass4']['mean']['8b_minus_1.7b']}, indent=1))


if __name__ == '__main__':
    main()

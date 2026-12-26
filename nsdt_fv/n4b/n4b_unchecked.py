#!/usr/bin/env python3
"""N4B unchecked samples (review 1 of t-2026-12-26-nsdt-fv-n4b-pilot): which samples had a candidate the checker never
judged (REPL crash or timeout while elaborating the file prefix, or a check timeout), and how far they can move the
reported figures.

  python3 -m nsdt_fv.n4b.n4b_unchecked [--pod nsdt_fv/runs/N4B/pod] [--out nsdt_fv/runs/N4B] [--reps 10000]

N_PLAN 7a item 4 counts an unchecked candidate as a failure; the committed report.json / report_strict.json follow that
rule and stay the reported figures. This script gives the other end: it reruns the unchanged n4b_report.py on a copy of
the outcomes in which every unchecked sample is counted as solved (an upper bound; no sample was rechecked). It also
reruns the reported case and asserts that it reproduces the committed report's figures, so both ends come from the same
code. Writes runs/N4B/unchecked.json.
"""
import argparse
import contextlib
import gzip
import io
import json
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

from nsdt_fv.n4b import n4b_report as R

CHECKED = ('pass', 'fail')
KEYS = ('main_second_stage_gain_pass4', 'accuracy', 'own_vs_base', 'first_stage_gain_pass4',
        'first_stage_after_second_pass4', 'cross_stage_before_training_pass4', 'main_without_gt_failures', 'reading')


def unchecked(r):
    return bool(r.get('cand')) and r.get('result') not in CHECKED


def as_solved(r):
    return dict(r, result='pass', sorry=False, axioms=['propext'], upper_bound=True)


def run_report(pod, rule, reps, flip):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        p = td / 'pod'
        p.mkdir()
        for f in ('sets_public.json', 'unit_times.json'):
            shutil.copy(pod / f, p / f)
        with gzip.open(p / 'outcomes.jsonl.gz', 'wt') as f:
            for l in gzip.open(pod / 'outcomes.jsonl.gz', 'rt'):
                r = json.loads(l)
                f.write(json.dumps(as_solved(r) if flip and unchecked(r) else r) + '\n')
        argv = sys.argv
        sys.argv = ['n4b_report', '--pod', str(p), '--out', str(td / 'out'), '--reps', str(reps), '--sim-reps', '0',
                    '--rule', rule]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                R.main()
        finally:
            sys.argv = argv
        sfx = '' if rule == 'item' else '_strict'
        return json.loads((td / 'out' / f'report{sfx}.json').read_text())


def cells(rows, items):
    un = [r for r in rows if unchecked(r)]
    out = []
    for (u, h), n in sorted(Counter((r['unit'], r['h']) for r in un).items()):
        mine = [r for r in rows if (r['unit'], r['h']) == (u, h)]
        out.append({'unit': u, 'h': h, 'stage': items[h]['stage'], 'set': items[h]['set'], 'unchecked': n,
                    'distinct_unchecked_candidates': len({r['cand'] for r in mine if unchecked(r)}),
                    'results': dict(sorted(Counter(r['result'] for r in mine if unchecked(r)).items())),
                    'checked_samples': sum(1 for r in mine if not unchecked(r)),
                    'checked_solved': sum(1 for r in mine if r.get('result') == 'pass')})
    return len(un), out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pod', default=str(R.PKG / 'runs' / 'N4B' / 'pod'))
    ap.add_argument('--out', default=str(R.PKG / 'runs' / 'N4B'))
    ap.add_argument('--reps', type=int, default=10000)
    a = ap.parse_args()
    pod, out = Path(a.pod), Path(a.out)
    items = {x['h']: x for x in json.loads((pod / 'sets_public.json').read_text())['items']}
    rows = [json.loads(l) for l in gzip.open(pod / 'outcomes.jsonl.gz', 'rt')]
    n, cl = cells(rows, items)
    res = {'definition': 'unchecked = a sample with a candidate whose checker result is neither pass nor fail',
           'n_unchecked': n, 'cells': cl,
           'bound': 'upper_bound = every unchecked sample counted as solved (n4b_report.py unchanged, run on a modified '
                    'copy of the outcomes, same seed and resamples); reported = N_PLAN 7a item 4 (unchecked = failure), '
                    'identical to the committed report'}
    for rule in ('item', 'strict'):
        sfx = '' if rule == 'item' else '_strict'
        committed = json.loads((out / f'report{sfx}.json').read_text())
        rep = run_report(pod, rule, a.reps, False)
        for k in KEYS:      # the reported end must be the committed report (same code, same seed)
            assert rep[k] == committed[k], ('reported case differs from committed', rule, k)
        up = run_report(pod, rule, a.reps, True)
        res[f'rule_{rule}'] = {'reported': {k: committed[k] for k in KEYS}, 'upper_bound': {k: up[k] for k in KEYS}}
    (out / 'unchecked.json').write_text(json.dumps(res, indent=1) + '\n')
    it = res['rule_item']
    print(json.dumps({'n_unchecked': n, 'cells': cl,
                      'main_mean': [it['reported']['main_second_stage_gain_pass4']['mean'],
                                    it['upper_bound']['main_second_stage_gain_pass4']['mean']],
                      'reading': [it['reported']['reading'], it['upper_bound']['reading']]}, indent=1))


if __name__ == '__main__':
    main()

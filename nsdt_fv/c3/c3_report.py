#!/usr/bin/env python3
"""C3 report on the pod (order t-2026-12-20-nsdt-fv-c3; plan Section 7 metrics, gate G2; Appendix A.6 tables).

  python c3_report.py [--final]      -> ~/c3/run/commit/c3_report.{json,md}

For every arm (B2, B2c) and context mode: the accuracy matrix a(t, j) at pass@8 (own and next stage, and the frozen
base on every stage) and at pass@4 (every measured cell, the first 4 samples), the metrics of c3_lib.metrics (LA, FWD
at pass@8; ACC, F, BWT at pass@4, as Ben's C3 notebook), the stage-stratified bootstrap interval of F
(c3_lib.bootstrap_F, 2,000 resamples, seed 0), and G2: F of B2 with curated context >= 0.05 (plan: "forgets 5 points
or more"). Only units whose generation and checks are both done enter the matrix; the rest are listed as missing.
A sample passes when the fast checker's row for its candidate says 'pass' without sorry (as C2).
"""
import gzip
import json
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import c2_lib as L2  # noqa: E402
import c3_lib as L3  # noqa: E402

H = Path(os.path.expanduser('~'))
R = Path(os.environ.get('C3RUN', H / 'c3' / 'run'))
S = 'qwen3-1.7b'
ARMS = ['B2', 'B2c']
MODES = ['curated', 'retrieved']
G2_MARGIN = 0.05


def uname(arm, t, mode):
    return f'{S}__base__s00__{mode}' if t == 0 else f'{S}__{arm}__s{t:02d}__{mode}'


def rows_of(u):
    p = R / 'check' / u / 'rows.jsonl'
    out = {}
    if p.exists():
        for l in p.read_text().splitlines():
            if l.strip():
                r = json.loads(l)
                out[r['job']] = r
    return out


def unit_data(u):
    rows = rows_of(u)
    res = defaultdict(dict)
    toks, fin, ext = [], Counter(), Counter()
    pending = 0
    for f in sorted((R / 'gens' / u).glob('chunk_*.jsonl.gz')):
        for l in gzip.open(f, 'rt'):
            r = json.loads(l)
            toks.append(r['n_tokens'])
            fin[r['finish']] += 1
            ext[r['extract']] += 1
            ok = False
            if r['cand']:
                row = rows.get(f"{u}|{r['id']}|{L2.cand_hash(r['cand'])}")
                if row is None:
                    pending += 1
                else:
                    ok = row.get('result') == 'pass' and not row.get('sorry')
            res[r['id']][str(r['k'])] = ok
    n = sum(fin.values())
    info = {'samples': n, 'obligations': len(res), 'mean_tokens': round(sum(toks) / max(1, n)),
            'answer_cut_share': round(fin.get('length', 0) / max(1, n), 4), 'extraction': dict(ext),
            'distinct_candidates_checked': len(rows), 'checks_pending': pending,
            'check_results': dict(Counter(r.get('result') for r in rows.values())),
            'prefix_error_rows': sum(1 for r in rows.values() if r.get('prefix_error')),
            'gen_done': (R / 'done' / f'gen.{u}').exists(), 'check_done': (R / 'done' / f'check.{u}').exists()}
    return dict(res), info


def f3(x):
    return '-' if x is None else f'{x:.3f}'


def main():
    final = '--final' in sys.argv
    es = json.loads((R / 'prep' / 'eval_sets.json').read_text())
    stages = es['stages']
    T = len(stages)
    tbi = {i: es['test_by_stage'][s] for i, s in enumerate(stages, 1)}
    times = json.loads((R / 'unit_times.json').read_text()) if (R / 'unit_times.json').exists() else {}
    rep = {'experiment': 'C3', 'order': 't-2026-12-20-nsdt-fv-c3', 'base': 'Qwen/Qwen3-1.7B', 'arms': ARMS,
           'modes': MODES, 'stages': stages, 'eval_sets': {k: es[k] for k in ('seed', 'n_per_stage', 'n_eval',
           'eval_sha256', 'eligible_per_stage', 'excluded_reasons', 'test_per_stage')},
           'eval_per_stage': {s: len(es['test_by_stage'][s]) for s in stages},
           'sampling': {'temperature': 0.6, 'top_p': 0.95, 'reasoning': 'none (enable_thinking False, notebook C3)',
                        'n_own_next': 8, 'n_retention': 4},
           'units': {}, 'train': {}, 'arms_result': {}, 'missing': [], 'generated_at': time.strftime('%FT%TZ', time.gmtime()),
           'final': final, 'unit_times': times}
    cap = json.loads((H / 'c3' / 'cap.json').read_text())
    rep['sampling']['answer_cap'] = cap['answer_cap']
    for f in ('guard.json', 'pool.json'):
        d = json.loads((R / 'prep' / f).read_text())
        if f == 'guard.json':
            d = dict(d, raised_items=d['raised_items'][:50])
        else:
            d = {k: v for k, v in d.items() if k != 'dropped_ids'}
        rep[f.split('.')[0]] = d
    gt = rows_of('gt')
    rep['canary'] = {'jobs': len(gt), 'gt_pass': sum(1 for j, r in gt.items() if j.startswith('gt|') and r.get('result') == 'pass'),
                     'gt_total': sum(1 for j in gt if j.startswith('gt|')),
                     'neg_pass': sum(1 for j, r in gt.items() if j.startswith('neg_') and r.get('result') == 'pass' and not r.get('sorry')),
                     'neg_total': sum(1 for j in gt if j.startswith('neg_')),
                     'aux_gt_pass': sum(1 for j, r in gt.items() if j.startswith('aux_gt|') and r.get('result') == 'pass'),
                     'aux_gt_total': sum(1 for j in gt if j.startswith('aux_gt|')), 'done': (R / 'done' / 'check.gt').exists()}
    md_tables = []
    data = {}
    for mode in MODES:
        u = uname(None, 0, mode)
        data[u] = unit_data(u)
    g2 = None
    for arm in ARMS:
        ad = R / 'adapters' / S / arm
        for t in range(1, T + 1):
            p = ad / f's{t:02d}' / 'done.json'
            rep['train'][f'{arm}:s{t:02d}'] = json.loads(p.read_text()) if p.exists() else None
        for mode in MODES:
            per_t = {}
            for t in range(0, T + 1):
                u = uname(arm, t, mode)
                if u not in data:
                    data[u] = unit_data(u)
                res, info = data[u]
                rep['units'][u] = dict(info, gpu_minutes=times.get(u, {}).get('minutes'))
                if info['gen_done'] and info['check_done']:
                    per_t[t] = res
                elif u not in rep['missing']:
                    rep['missing'].append(u)
            a8 = L3.matrix(per_t, tbi, 8)
            a4 = L3.matrix(per_t, tbi, 4)
            m = L3.metrics(a8, a4, T)
            lo, hi = L3.bootstrap_F(per_t, tbi, T, n=2000, seed=0) if T in per_t else (None, None)
            key = f'{arm}|{mode}'
            rep['arms_result'][key] = {'a8': {str(t): {str(j): v for j, v in r.items()} for t, r in a8.items()},
                                       'a4': {str(t): {str(j): v for j, v in r.items()} for t, r in a4.items()},
                                       'metrics': m, 'F_ci95': [lo, hi], 'stages_measured': sorted(per_t)}
            if arm == 'B2' and mode == 'curated':
                g2 = {'F': m['F'], 'ci95': [lo, hi], 'margin': G2_MARGIN, 'decided': m['F'] is not None and T in per_t,
                      'passes': (m['F'] >= G2_MARGIN) if m['F'] is not None and T in per_t else None}
            for k, a in (('pass@8', a8), ('pass@4', a4)):
                hdr = '| t \\ j | ' + ' | '.join(f'{j} {stages[j - 1]}' for j in range(1, T + 1)) + ' |'
                lines = [f'#### {arm}, {mode}, {k}', '', hdr, '|' + '---|' * (T + 1)]
                for t in range(0, T + 1):
                    lines.append(f'| {t} | ' + ' | '.join(f3(a.get(t, {}).get(j)) for j in range(1, T + 1)) + ' |')
                md_tables += lines + ['']
    rep['g2'] = g2
    gpu = sum(v.get('minutes', 0) for v in times.values())
    rep['gpu_hours_queue'] = round(gpu / 60, 2)
    R.joinpath('commit').mkdir(exist_ok=True)
    (R / 'commit' / 'c3_report.json').write_text(json.dumps(rep, indent=1))
    ml = ['# C3 report (generated by c3_report.py)', '', f"generated {rep['generated_at']}, final {final}", '',
          '## Metrics (LA, FWD at pass@8; ACC, F, BWT at pass@4; F interval: stage-stratified bootstrap, 2,000)', '',
          '| arm | mode | LA | FWD | ACC | F | F 95% CI | BWT | LA@4 | stages measured |', '|---|---|---|---|---|---|---|---|---|---|']
    for key, v in rep['arms_result'].items():
        m = v['metrics']
        ci = v['F_ci95']
        ml.append(f"| {key.split('|')[0]} | {key.split('|')[1]} | {f3(m['LA'])} | {f3(m['FWD'])} | {f3(m['ACC'])} | "
                  f"{f3(m['F'])} | [{f3(ci[0])}, {f3(ci[1])}] | {f3(m['BWT'])} | {f3(m['LA_at4'])} | {v['stages_measured']} |")
    ml += ['', '## Gate G2', '', f"F(B2, curated) = {f3(g2['F'])} (95% CI [{f3(g2['ci95'][0])}, {f3(g2['ci95'][1])}]); "
           f"needs >= {G2_MARGIN}: " + ('PASSES' if g2['passes'] else ('does not pass' if g2['decided'] else 'not decided')), '',
           '## Accuracy matrices', ''] + md_tables
    ml += ['## Units', '', '| unit | samples | mean tokens | answer cut | candidates checked | pending | prefix errors | gen | checks | GPU min |',
           '|---|---|---|---|---|---|---|---|---|---|']
    for u, i in rep['units'].items():
        ml.append(f"| {u} | {i['samples']} | {i['mean_tokens']} | {i['answer_cut_share']:.1%} | {i['distinct_candidates_checked']} | "
                  f"{i['checks_pending']} | {i['prefix_error_rows']} | {i['gen_done']} | {i['check_done']} | {i['gpu_minutes']} |")
    ml += ['', '## Training', '', '| arm:stage | epochs | examples (last epoch) | skipped too long | mean loss per epoch | minutes |', '|---|---|---|---|---|---|']
    for k, d in rep['train'].items():
        if d:
            ml.append(f"| {k} | {d['epochs']} | {d['log'][-1]['examples']} | {d['log'][-1]['skipped_too_long']} | "
                      + ', '.join('%.3f' % x['mean_loss'] for x in d['log']) + f" | {d['minutes']} |")
        else:
            ml.append(f'| {k} | not trained | | | | |')
    ml += ['', f"Missing units (not in the matrix): {rep['missing'] or 'none'}", '',
           f"Canary: {rep['canary']}", '', f"GPU hours (queue wall time of GPU units): {rep['gpu_hours_queue']}"]
    (R / 'commit' / 'c3_report.md').write_text('\n'.join(ml) + '\n')
    print(json.dumps({'g2': g2, 'missing': len(rep['missing']), 'metrics': {k: v['metrics'] for k, v in rep['arms_result'].items()}}))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Check the figures of FINDINGS_DRAFT.md against their committed sources.

  python3 nsdt_fv/reports/findings_check.py   -> nsdt_fv/reports/findings_figures.md ; exit 1 on any mismatch

Each row formats a value read from its source and requires the resulting text to stand in the draft. Rows marked
'report text' look for a quoted passage in a report instead, because no committed table holds the figure.
findings_n2fix.json is written by findings_n2fix.py from committed outcomes; run that first if the runs change.
"""
import json
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRAFT = ' '.join((ROOT / 'reports/FINDINGS_DRAFT.md').read_text().split())
ROWS = []


def load(p):
    return json.loads((ROOT / p).read_text())


def sg(x, d=1, scale=100):
    # half-up on the stored decimals: N2's report.json keeps 4 decimals, so ties such as 0.0905 occur (N2.md: 9.1)
    v = (Decimal(repr(float(x))) * scale).quantize(Decimal(1).scaleb(-d), ROUND_HALF_UP)
    return ('−' if v < 0 else '+') + f'{abs(v)}'


def iv(c, scale=100):
    return f'({sg(c[0], scale=scale)} to {sg(c[1], scale=scale)})'


def pc(x, d=1, scale=100):
    return f"{(Decimal(repr(float(x))) * scale).quantize(Decimal(1).scaleb(-d), ROUND_HALF_UP)}"


def row(what, text, src):
    ROWS.append((what, text, src, text in DRAFT))


def quote(what, text, rep, passage):
    ok = ' '.join(passage.split()) in ' '.join((ROOT / 'reports' / rep).read_text().split())
    ROWS.append((what, text, f'reports/{rep} (report text)', ok and text in DRAFT))


# G1: the three measurements
f = 'runs/C3/g1/c2_report.json'
g = load(f)['g1']['qwen3-1.7b']
row('C3 G1, pooled and stage average', f"{sg(g['difference_pooled'])} {iv(g['ci95_pooled'])} | "
    f"{sg(g['difference_stage_avg'])} {iv(g['ci95_stage_avg'])} | not passed", f)
row('C3 G1, frozen arm', '| B1, retrieved |' if g['best_frozen'] == 'B1:retrieved' else 'NOT B1', f)
f = 'runs/N2/report.json'
n = load(f)
row('N2 G1, pooled and stage average', f"{sg(n['g1']['pooled']['point'])} {iv(n['g1']['pooled']['ci95'])} | "
    f"{sg(n['g1']['stage']['point'])} {iv(n['g1']['stage']['ci95'])} | {'failed' if n['g1']['decision'] == 'fail' else '?'}", f)
row('N2 items', f"{n['g1']['pooled']['items']} items (475 whole proofs, 288 finer steps)", f)
b = n['breakdowns']
row('N2 items, whole and finer', f"{b['whole_only']['pooled']['items']} whole proofs, {b['finer_only']['pooled']['items']} finer steps", f)
f = 'runs/N2fix/report.json'
x = load(f)
P, S = x['g1']['pooled'], x['g1']['stage']
row('N2fix G1, first paragraph', f"{sg(P['point'])} points of pass@8 pooled {iv(P['ci95'])} and {sg(S['point'])} as a "
    f"stage average {iv(S['ci95'])}", f)
row('N2fix G1, table', f"{sg(P['point'])} {iv(P['ci95'])} | {sg(S['point'])} {iv(S['ci95'])} | "
    f"{'passes' if x['g1']['decision'] == 'pass' else '?'}", f)
row('N2fix G1 threshold', f"threshold of {round(100 * x['threshold'])}", f)
row('N2fix rates', f"{pc(P['b6_rate'])}% trained and {pc(P['frozen_rate'])}% frozen, pooled pass@8", f)
# extras: pass@1, pass@8, one distinct (763 gate items)
f = 'runs/N2fix/extras.json'
e = load(f)
for name, r in (('B0, frozen', e['N2fix']['B0']['combined']), ('B6, N2 (shared seed)', e['N2']['B6c']['combined']),
                ('B6, N2fix (seed per attempt)', e['N2fix']['B6c']['combined'])):
    row(f'extras {name}', f"| {name} | {r['one_distinct']} | {pc(r['pass@1'])}% | {pc(r['pass@8'])}% |", f)
a1, b1 = e['N2']['B6c']['combined']['pass@1'], e['N2fix']['B6c']['combined']['pass@1']
row('pass@1 flat', f"pass@1 went from {pc(a1)}% to {pc(b1)}%", f)
row('pass@1 difference', f"At pass@1, B6 minus B0 is {pc(b1 - e['N2fix']['B0']['combined']['pass@1'])} points", f)
# N2fix counts from committed outcomes
f = 'reports/findings_n2fix.json'
c = load(f)
u6 = c['N2fix']['qwen3-1.7b__B6__curated']
row('one distinct without candidate', f"{u6['items']} generated items {u6['one_distinct_no_candidate']} of the {u6['one_distinct']}", f)
row('genuinely repeated', f"about {u6['one_distinct_repeated_candidate']} items are genuinely repeated proofs", f)
iw = {k: c['N2fix'][f'qwen3-1.7b__{k}']['iris_lean_w2'] for k in ('B6__curated', 'B6__retrieved', 'B0__curated', 'B1__retrieved')}
ok = (iw['B6__curated']['no_candidate'] == iw['B6__curated']['attempts'] == iw['B6__retrieved']['no_candidate']
      and all(v['passed'] == 0 for v in iw.values()))
row('iris-lean@w2, B6', f"all {iw['B6__curated']['attempts']:,} attempts on its {iw['B6__curated']['items']} items give no checkable theorem"
    if ok else 'NOT ALL', f)
row('iris-lean@w2, B0 and B1', f"for B0 it is {iw['B0__curated']['no_candidate']:,} and for B1 {iw['B1__retrieved']['no_candidate']} "
    f"of {iw['B0__curated']['attempts']:,}", f)
b0c, b6c = c['N2fix']['qwen3-1.7b__B0__curated'], u6
row('no candidate outside iris-lean@w2', f"{pc(b0c['other_stages_no_candidate'] / b0c['other_stages_attempts'])}% of B0's attempts and "
    f"{pc(b6c['other_stages_no_candidate'] / b6c['other_stages_attempts'])}% of B6's", f)
row('stored raw text', f"{c['n2_one_answer_two_counts']['qwen3-1.7b__B6__curated']['stored_raw']} of "
    f"{c['n2_one_answer_two_counts']['qwen3-1.7b__B6__curated']['attempts']:,} attempts per unit", 'runs/N2fix/pod/cause_counts_v2.json')
f = 'runs/N2fix/pod/other_runs_counts.json'
o = load(f)['c3/qwen3-1.7b__B6__curated']
row('C3 B6 seed fault', f"{o['items_one_distinct_answer']} of {o['items']} items have one distinct answer", f)
# general skill: the pilot
f = 'runs/N4B/report.json'
q = load(f)
A = q['accuracy']
L, F = 'lean4lean@n4b', 'FLT@n4b'
row('pilot table, lean4lean', f"| lean4lean | {A['base'][L]['pass4']:.1f} | {A['o2r1'][L]['pass4']:.1f} (after FLT) | "
    f"{A['o2r2'][L]['pass4']:.1f} (after FLT plus lean4lean) |", f)
row('pilot table, FLT', f"| FLT | {A['base'][F]['pass4']:.1f} | {A['o1r1'][F]['pass4']:.1f} (after lean4lean) | "
    f"{A['o1r2'][F]['pass4']:.1f} (after lean4lean plus FLT) |", f)
row('pilot, share before own training', f"{A['o2r1'][L]['pass4']:.1f} of the {A['o2r2'][L]['pass4']:.1f} points came before any lean4lean training", f)
nc = q['no_checkable_theorem_share']['base']
row('pilot, no checkable theorem', f"{round(100 * nc[L])}% of lean4lean samples and {round(100 * nc[F])}% of FLT samples had no "
    f"checkable theorem", f)
row('pilot, after training', 'and after any training none' if all(v == 0 for k, r in q['no_checkable_theorem_share'].items()
                                                                     if k != 'base' for v in r.values()) else 'NOT ZERO', f)
m = q['main_second_stage_gain_pass4']
for k, lab in (('FLT (order 1: after lean4lean -> after FLT)', 'FLT (after lean4lean, then FLT)'),
               ('lean4lean (order 2: after FLT -> after lean4lean)', 'lean4lean (after FLT, then lean4lean)'), ('mean', 'mean')):
    row(f'pilot main, {lab}', f"| {lab} | {sg(m[k][0], scale=1)} {iv(m[k][1], scale=1)} |", f)
row('pilot main, first paragraph', f"{sg(m['mean'][0], scale=1)} points of pass@4 {iv(m['mean'][1], scale=1)}", f)
row('pilot reading', f'is "{q["reading"]}"', f)
d = q['detectable']['rows']
row('pilot power', f"total forgetting with power {d[0]['power']:.2f} and the loss of half the gain with power {d[1]['power']:.2f}"
    if d[0]['r_lost'] == 1.0 and d[1]['r_lost'] == 0.5 and d[0]['gain_pts'] == d[1]['gain_pts'] == 1.3 else 'ROWS', f)
row('pilot gate items', f"{q['n_gate'][L]} and {q['n_gate'][F]} gate items", f)
row('full stream hours', f"{q['gpu']['full_stream']['T']} stages with two seeds: {q['gpu']['full_stream']['two_seeds_total_h']} GPU-hours", f)
quote('pilot unchecked samples', '8 samples in one cell left unchecked', 'N4B.md', 'All 8 unchecked samples are in order 1 after lean4lean')
quote('8B sketch', 'about 7 A100-hours, about $15', 'N4B.md', '| this pilot again at 8B | 2.94 | ~7 | ~$15 |')
quote('N4A viable', '15 viable repositories in 10 different areas', 'N4A.md', '**15 viable repositories in 10 different areas**')
quote('N4A needed gain', 'about 10 points of pass@4', 'N4A.md', 'the own-stage gain must be at least **10 points of pass@4**')
# G2
f = 'runs/C3/run/c3_report.json'
r3c = load(f)
g = r3c['g2']
row('C3 F', f"F was {100*g['F']:.1f} points of pass@4 {iv(g['ci95'])}", f)
bc = r3c['arms_result']['B2c|curated']
row('C3 B2c F', f"B2c (a rank-64 adapter on the top third of the layers) had F {pc(bc['metrics']['F'])} {iv(bc['F_ci95'])}", f)
row('C3 B2c F, first paragraph', f"lost {pc(bc['metrics']['F'])} points {iv(bc['F_ci95'])}", f)
f = 'runs/N3/report.json'
r3 = load(f)
g = r3['gate']
row('N3 F', f"had F {sg(g['F_mean'])} {iv(g['ci95_mean'])}", f)
row('N3 F, first paragraph', f"{sg(g['F_mean'])} points {iv(g['ci95_mean'])}", f)
row('N3 F per seed', f"{sg(g['F_seed1'])} {iv(g['ci95_seed1'])} and {sg(g['F_seed2'])} {iv(g['ci95_seed2'])}", f)
row('N3 F over six stages', f"7/6 as large, still about {100*g['F_mean']*7/6:.1f}", f)
row('N3 half-width', f"N3 observed about {50*(g['ci95_mean'][1]-g['ci95_mean'][0]):.1f}", f)
zero = all(mm['pass@8'][t].get('7', 0) == 0 for mm in r3['matrices'].values() for t in mm['pass@8'])
row('stage 7 never solved', "No model solved any gate item of iris-lean's second window" if zero else 'NOT ZERO', f)
pn = r3['plugin_null_bias_points_sim'].values()
row('plug-in bias', f'+{min(pn):.1f} to +{max(pn):.1f} points in simulation', f)
quote('cross-fit bias', 'off by less than 0.1 points', 'N3.md', "E3's bias at F = 0 was −0.07 to +0.03 points")
quote('B6 sample agreement in N_PLAN 4a / N3', "identical samples (83% of items)", 'N3.md', "far below N2-B6's 83%")
f = 'runs/C3/run/crash_sensitivity.json'
cs = load(f)
row('C3 crashes as passes', f"from {100*cs['as_run|B2|curated']['F']:.1f} to {100*cs['all_crash_pass|B2|curated']['F']:.1f} points", f)
quote('C3 crash counts, B2 (10, 2, 81)', '52 candidate proofs', 'C3.md', '| B2 | 13,421 | 10 | 2 | 81 | 0 |')
quote('C3 crash counts, B2c (42, 5, 124)', 'leaving 205 candidates unchecked', 'C3.md', '| B2c | 13,913 | 42 | 5 | 124 | 1 |')
# learned
f = 'reports/findings_learned.json'
dl = load(f)
a = dl['stages_1_to_7']
P = {k: v['mean'] for k, v in a.items()}
row('frozen base', f"| frozen base | {100*P['base']['point']:.1f}% |", f)
row('just before', f"| just before training on the stage | {100*P['before']['point']:.1f}% |", f)
row('right after', f"| right after training on the stage | {100*P['own']['point']:.1f}% | {sg(P['own_minus_base']['point'])} "
    f"{iv(P['own_minus_base']['ci95'])} |", f)
row('at the end', f"| after the last stage | {100*P['end']['point']:.1f}% | {sg(P['end_minus_base']['point'])} "
    f"{iv(P['end_minus_base']['ci95'])} |", f)
row('stage training alone', f"{sg(P['own_minus_before']['point'])} points {iv(P['own_minus_before']['ci95'])}", f)
row('5 points as shares', f"{5/P['own_minus_before']['point']:.0f}% of that, or {5/P['own']['point']:.0f}% of everything", f)
o = P['own_minus_end']
row('rise after own training', f"rose by {-100*o['point']:.1f} points ({-100*o['ci95'][1]:.1f} to {-100*o['ci95'][0]:.1f})", f)
for k, (st, v) in enumerate(dl['per_stage_mean_of_seeds'].items(), 1):
    repo, w = st.split('@w')
    row(f'stage {k}', f"| {k} {repo}, window {w} | {100*v['before']:.1f} | {100*v['own']:.1f} | {100*v['end']:.1f} |", f)
# samples
f = 'reports/findings_samples.json'
s = load(f)
row('frozen stage averages', f"{100*s['N2']['B0__curated']['pass@8']['stage_average']:.1f}% in N2 and "
    f"{100*s['N3']['base__s00']['pass@8']['stage_average']:.1f}% in N3", f)
# sizes, costs
f = 'runs/N2/sets.json'
z = load(f)
tr = [sum(len(z['sets'][k]['ids'][x]) for k in ('train_whole', 'train_finer')) for x in z['stages']]
row('training items per stage', f'from {min(tr)} to {max(tr)} items per stage', f)
row('training items, total', f'({sum(tr):,} against 2,053)', f)
quote('C1 obligations', '2,068 training and 523 test obligations', 'C1.md', '(wake 2,068, test 523')
quote('C2 best base', '(12 of 160)', 'C2.md', 'Qwen3-1.7B B0 solves 12/160')
quote('C3 training items', '2,053', 'N3.md', "1.5 times C3's 2,053")
quote('C3 G2 items', 'G2 on 363', 'C3.md', '363 obligations (44/15/64/64/43/16/64/53)')
quote('lean-mlir cost', 'about 69 CPU-hours against 8 allowed', 'N2.md', '(about 69 CPU-h) against 8')
quote('N2 forecast half-width', 'a half-width of about 2.8 points', 'N2.md', 'half-width of 2.7 to 2.9 points')
quote('toy base size', 'frozen 0.8M-parameter base', 'G0.md', 'a cap on a frozen 0.8M-parameter base')
quote('N1 finer items', '288 non-trivial finer test items', 'N1.md', '(475 whole and 288 finer)')

bad = [r for r in ROWS if not r[3]]
out = ['# Figures of FINDINGS_DRAFT.md and their sources', '',
       'Written by findings_check.py. "yes" means the text, formatted from the source, stands in the draft.', '',
       '| figure | text in the draft | source | matches |', '|---|---|---|---|']
out += [f"| {w} | {t.replace('|', '/').strip(' /')} | {src} | {'yes' if ok else 'NO'} |" for w, t, src, ok in ROWS]
(ROOT / 'reports/findings_figures.md').write_text('\n'.join(out) + '\n')
print(f'{len(ROWS) - len(bad)} of {len(ROWS)} figures match')
for r in bad:
    print('MISMATCH', r[:3])
sys.exit(1 if bad else 0)

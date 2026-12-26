#!/usr/bin/env python3
"""Check the figures of FINDINGS_DRAFT.md against their committed sources.

  python3 nsdt_fv/reports/findings_check.py   -> nsdt_fv/reports/findings_figures.md ; exit 1 on any mismatch

Each row formats a value read from its source and requires the resulting text to stand in the draft. Rows marked
'report text' look for a quoted passage in a report instead, because no committed table holds the figure.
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


def sg(x, d=1):
    # half-up on the stored decimals: N2's report.json keeps 4 decimals, so ties such as 0.0905 occur (N2.md: 9.1)
    v = (Decimal(repr(float(x))) * 100).quantize(Decimal(1).scaleb(-d), ROUND_HALF_UP)
    return ('−' if v < 0 else '+') + f'{abs(v)}'


def iv(c):
    return f'({sg(c[0])} to {sg(c[1])})'


def row(what, text, src):
    ROWS.append((what, text, src, text in DRAFT))


def quote(what, text, rep, passage):
    ok = ' '.join(passage.split()) in ' '.join((ROOT / 'reports' / rep).read_text().split())
    ROWS.append((what, text, f'reports/{rep} (report text)', ok and text in DRAFT))


# G1
f = 'runs/C3/g1/c2_report.json'
g = load(f)['g1']['qwen3-1.7b']
row('C3 G1, stage average', f"{sg(g['difference_stage_avg'])} points of pass@8 as a stage average {iv(g['ci95_stage_avg'])}", f)
row('C3 G1, pooled', f"{sg(g['difference_pooled'])} pooled {iv(g['ci95_pooled'])}", f)
f = 'runs/N2/report.json'
n = load(f)
for k, name in (('pooled', 'pooled'), ('stage', 'as a stage average')):
    row(f'N2 G1, {name}', f"{sg(n['g1'][k]['point'])} {name} {iv(n['g1'][k]['ci95'])}", f)
row('N2 G1, first paragraph', f"{sg(n['g1']['pooled']['point'])} points pooled (95% interval "
    f"{sg(n['g1']['pooled']['ci95'][0])} to {sg(n['g1']['pooled']['ci95'][1])})", f)
b = n['breakdowns']
row('N2 whole proofs', f"{sg(b['whole_only']['pooled']['point'])} pooled {iv(b['whole_only']['pooled']['ci95'])}", f)
row('N2 finer steps', f"{sg(b['finer_only']['pooled']['point'])} {iv(b['finer_only']['pooled']['ci95'])}", f)
row('N2 items', f"{n['g1']['pooled']['items']} items ({b['whole_only']['pooled']['items']} whole proofs, "
    f"{b['finer_only']['pooled']['items']} finer steps)", f)
# samples
f = 'reports/findings_samples.json'
s = load(f)
for u, name in (('B0__curated', 'B0, frozen'), ('B6__curated', 'B6, trained')):
    r = s['N2'][u]
    row(f'samples {name}', f"| {name} | {r['one_distinct_candidate']} of {r['items']} | {100*r['pass@1']['pooled']:.2f}% | "
        f"{100*r['pass@8']['pooled']:.2f}% |", f)
b0, b6 = (s['N2'][u] for u in ('B0__curated', 'B6__curated'))
row('gain from seven more attempts', f"added {100*(b0['pass@8']['pooled']-b0['pass@1']['pooled']):.1f} points for the frozen "
    f"model and {100*(b6['pass@8']['pooled']-b6['pass@1']['pooled']):.1f} for the trained one", f)
e1, e2 = (s['N3'][f'B2-seed{k}__s08'] for k in (1, 2))
row('N3 single answers', f"only {e1['one_distinct_candidate']} and {e2['one_distinct_candidate']} of the same {e1['items']} items", f)
row('frozen stage averages', f"{100*b0['pass@8']['stage_average']:.1f}% in N2 and "
    f"{100*s['N3']['base__s00']['pass@8']['stage_average']:.1f}% in N3", f)
c6, c0 = (load(f'runs/C3/g1/check_summary.qwen3-1.7b__{u}.json')['jobs'] for u in ('B6__curated', 'B0__curated'))
row('C3 distinct answers', f'{c6} distinct answers checked for B6, {c0} for B0', 'runs/C3/g1/check_summary.*.json')
# G2
f = 'runs/C3/run/c3_report.json'
g = load(f)['g2']
row('C3 F', f"F was {100*g['F']:.1f} points of pass@4 {iv(g['ci95'])}", f)
f = 'runs/N3/report.json'
r3 = load(f)
g = r3['gate']
row('N3 F', f"F was {sg(g['F_mean'])} {iv(g['ci95_mean'])}", f)
row('N3 F, first paragraph', f"{sg(g['F_mean'])} points {iv(g['ci95_mean'])}", f)
row('N3 F per seed', f"{sg(g['F_seed1'])} {iv(g['ci95_seed1'])} and {sg(g['F_seed2'])} {iv(g['ci95_seed2'])}", f)
row('N3 F over six stages', f"7/6 as large, still about {100*g['F_mean']*7/6:.1f}", f)
row('N3 half-width', f"N3 observed about {50*(g['ci95_mean'][1]-g['ci95_mean'][0]):.1f}", f)
zero = all(m['pass@8'][t].get('7', 0) == 0 for m in r3['matrices'].values() for t in m['pass@8'])
row('stage 7 never solved', "No model solved any gate item of iris-lean's second window" if zero else 'NOT ZERO', f)
pn = r3['plugin_null_bias_points_sim'].values()
row('plug-in bias', f'+{min(pn):.1f} to +{max(pn):.1f} points in simulation', f)
quote('cross-fit bias', 'off by less than 0.1 points', 'N3.md', "E3's bias at F = 0 was −0.07 to +0.03 points")
f = 'runs/C3/run/crash_sensitivity.json'
c = load(f)
row('C3 crashes as passes', f"from {100*c['as_run|B2|curated']['F']:.1f} to {100*c['all_crash_pass|B2|curated']['F']:.1f} points", f)
quote('C3 crash counts, B2 (10, 2, 81)', '52 candidate proofs', 'C3.md', '| B2 | 13,421 | 10 | 2 | 81 | 0 |')
quote('C3 crash counts, B2c (42, 5, 124)', 'leaving 205 candidates unchecked', 'C3.md', '| B2c | 13,913 | 42 | 5 | 124 | 1 |')
# learned
f = 'reports/findings_learned.json'
d = load(f)
a = d['stages_1_to_7']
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
for k, (st, v) in enumerate(d['per_stage_mean_of_seeds'].items(), 1):
    repo, w = st.split('@w')
    row(f'stage {k}', f"| {k} {repo}, window {w} | {100*v['before']:.1f} | {100*v['own']:.1f} | {100*v['end']:.1f} |", f)
# sizes, costs
f = 'runs/N2/sets.json'
z = load(f)
tr = [sum(len(z['sets'][k]['ids'][x]) for k in ('train_whole', 'train_finer')) for x in z['stages']]
row('training items per stage', f'from {min(tr)} to {max(tr)} items per stage', f)
row('training items, total', f'({sum(tr):,} against 2,053)', f)
f = 'runs/N2/unit_times.json'
u = load(f)
row('B6 evaluation time', ' and '.join(f"{u['qwen3-1.7b__B6__' + m]['minutes']:.0f}" for m in ('curated', 'retrieved'))
    + ' GPU-minutes', f)
quote('C1 obligations', '2,068 training and 523 test obligations', 'C1.md', '(wake 2,068, test 523')
quote('C2 best base', '(12 of 160)', 'C2.md', 'Qwen3-1.7B B0 solves 12/160')
quote('C3 training items', '2,053', 'N3.md', "1.5 times C3's 2,053")
quote('C3 G2 items', 'G2 on 363', 'C3.md', '363 obligations (44/15/64/64/43/16/64/53)')
quote('lean-mlir cost', 'about 69 CPU-hours against 8 allowed', 'N2.md', '(about 69 CPU-h) against 8')
quote('N2 forecast half-width', 'a half-width of about 2.8 points', 'N2.md', 'half-width of 2.7 to 2.9 points')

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

#!/usr/bin/env python3
"""Were the 8 samples per item different draws? N2's G1 arms and N3's rows, from the committed per-sample outcomes.

  python3 nsdt_fv/reports/findings_samples.py   -> nsdt_fv/reports/findings_samples.json

Reads runs/N2/outcomes.jsonl.gz, runs/N3/outcomes.jsonl.gz, runs/N2/sets.json, runs/N2/report.json. No new experiment.
Per unit: items whose 8 samples are one distinct candidate (all 884 items), and pass@1 (mean over the 8 samples) and
pass@8 on the 763 gate items, pooled and as stage average, under N2's strict solved rule.
Known-answer check: N2's published pass@8 of B0 and B6 curated must be reproduced, else nothing is written.
"""
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STD = {'propext', 'Classical.choice', 'Quot.sound'}
S = 'qwen3-1.7b__'


def solved(r):
    return (r.get('result') == 'pass' and not r.get('sorry') and r.get('axioms') is not None
            and set(r['axioms']) <= STD)


def main():
    sets = json.loads((ROOT / 'runs/N2/sets.json').read_text())
    stage = {i: j for k in ('test_whole', 'test_finer') for j, s in enumerate(sets['stages'])
             for i in sets['sets'][k]['ids'][s]}
    out = {}
    for run in ('N2', 'N3'):
        cells = defaultdict(lambda: defaultdict(dict))
        for line in gzip.open(ROOT / f'runs/{run}/outcomes.jsonl.gz', 'rt'):
            r = json.loads(line)
            cells[r['unit']][r['id']][int(r['k'])] = (solved(r), r.get('cand'))
        out[run] = {}
        for u, d in sorted(cells.items()):
            if run == 'N3' and not u.endswith(('__s00', '__s08')):
                continue
            gate = [i for i in d if i in stage]
            res = {'items': len(d), 'one_distinct_candidate': sum(len({c for _, c in v.values()}) == 1 for v in d.values()),
                   'gate_items': len(gate)}
            for name, f in (('pass@1', lambda v: sum(ok for ok, _ in v.values()) / 8),
                            ('pass@8', lambda v: float(any(ok for ok, _ in v.values())))):
                by = [[f(d[i]) for i in gate if stage[i] == j] for j in range(8)]
                res[name] = {'pooled': sum(map(sum, by)) / len(gate), 'stage_average': sum(sum(b) / len(b) for b in by) / 8}
            out[run][u.replace(S, '')] = res
    g1 = json.loads((ROOT / 'runs/N2/report.json').read_text())['g1']
    for key, name in (('b6_rate', 'B6__curated'), ('frozen_rate', 'B0__curated')):
        for a, b in (('pooled', 'pooled'), ('stage', 'stage_average')):
            if abs(g1[a][key] - out['N2'][name]['pass@8'][b]) > 6e-5:
                sys.exit(f"known-answer check failed: {name} {b}: N2 {g1[a][key]}, here {out['N2'][name]['pass@8'][b]}")
    print("known-answer check: N2's pass@8 of B0 and B6 curated reproduced")
    (ROOT / 'reports/findings_samples.json').write_text(json.dumps(out, indent=1) + '\n')
    for run, us in out.items():
        for u, r in us.items():
            print(run, u, f"one candidate {r['one_distinct_candidate']}/{r['items']}", ' '.join(
                f"{m} {100*r[m]['pooled']:.2f}/{100*r[m]['stage_average']:.2f}" for m in ('pass@1', 'pass@8')))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""D1run review 1, finding 5: compare the step 0 check rows of the interrupted runs with the final rows, per job.
Offline. Writes <out> (JSON): for each earlier run (recover/step0_check_rows.partial_*.jsonl.gz), the jobs in common with
the final step0/check/rows.jsonl and every result transition (before -> final) with its count, plus the jobs whose pass
status changed.
  python3 nsdt_fv/runs/D1run/scripts/compare_check_runs.py nsdt_fv/runs/D1run <out.json>      (from the repository root)
"""
import gzip
import json
import sys
from collections import Counter
from pathlib import Path


def load(p):
    op = gzip.open if p.suffix == '.gz' else open
    d = {}
    for line in op(p, 'rt'):
        if line.strip():
            r = json.loads(line); d[r['job']] = r
    return d


run, outp = Path(sys.argv[1]), Path(sys.argv[2])
final = load(run / 'step0' / 'check' / 'rows.jsonl')
out = dict(final_rows=len(final), final_results=dict(Counter(r['result'] for r in final.values())), earlier={})
for p in sorted((run / 'recover').glob('step0_check_rows.partial_*.jsonl.gz')):
    x = load(p)
    com = sorted(set(x) & set(final))
    tr = Counter(f"{x[j]['result']} -> {final[j]['result']}" for j in com if x[j]['result'] != final[j]['result'])
    out['earlier'][p.name] = dict(rows=len(x), in_common=len(com), differ=sum(tr.values()), transitions=dict(tr.most_common()),
                                  pass_changed=[dict(job=j, before=x[j]['result'], final=final[j]['result']) for j in com
                                                if (x[j]['result'] == 'pass') != (final[j]['result'] == 'pass')])
outp.write_text(json.dumps(out, indent=1) + '\n')
for k, v in out['earlier'].items():
    print(k, v['rows'], 'rows,', v['in_common'], 'in common,', v['differ'], 'differ:', v['transitions'], 'pass changed:',
          len(v['pass_changed']))

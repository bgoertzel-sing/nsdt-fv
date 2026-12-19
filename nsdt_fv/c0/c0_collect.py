#!/usr/bin/env python3
"""C0 (pod side): gather the numbers to commit into $C0/collect/ (numbers and hashes only: no proof or error text,
no source). Files: build_times.csv (as recorded), t5_per_task.csv, t5_summary.json, fast_<run>.csv and
fast_<run>_summary.json for each fast-checker run, t6_compare.json when runs t6a and t6b both exist.
Message texts are replaced by the first 12 hex digits of their sha256."""
import csv
import hashlib
import json
import shutil
from pathlib import Path
import os

C0 = Path(os.environ.get('C0', os.path.expanduser('~/c0')))
OUT = C0 / 'collect'
OUT.mkdir(exist_ok=True)


def h(s):
    return hashlib.sha256(s.encode()).hexdigest()[:12] if s else ''


shutil.copy(C0 / 'build_times.csv', OUT / 'build_times.csv')
for p in C0.glob('build_progress.*'):
    shutil.copy(p, OUT / p.name)

t5 = C0 / 't5' / 't5_results.jsonl'
if t5.exists():
    rows = [json.loads(x) for x in t5.read_text().splitlines() if x.strip()]
    rows.sort(key=lambda r: r['id'])
    with open(OUT / 't5_per_task.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id', 'repo', 'success', 'time_s', 'error_sha12', 'error_kind'])
        for r in rows:
            err = r.get('error') or ''
            kind = ('' if r['success'] else 'timeout' if 'timeout' in err.lower() else
                    'missing_olean' if 'object file' in err else 'sorry' if "uses 'sorry'" in err else
                    'runner' if err.startswith('runner exception') else 'lean_error')
            w.writerow([r['id'], r['lean_root'], int(bool(r['success'])), r.get('time_s', ''), h(err), kind])
    summ = {}
    for r in rows:
        s = summ.setdefault(r['lean_root'], {'passed': 0, 'total': 0, 'time_s_sum': 0.0})
        s['total'] += 1
        s['passed'] += int(bool(r['success']))
        s['time_s_sum'] = round(s['time_s_sum'] + float(r.get('time_s') or 0), 1)
    (OUT / 't5_summary.json').write_text(json.dumps(summ, indent=1, sort_keys=True))

fast = C0 / 'fast'
cats = {}
for d in sorted(fast.glob('*')) if fast.exists() else []:
    if not (d / 'checks.jsonl').exists():
        continue
    rows = [json.loads(x) for x in (d / 'checks.jsonl').read_text().splitlines() if x.strip()]
    # rev-2 runs (summary has 'complete') get three more columns; rev-1 files stay byte-identical
    rev2 = (d / 'summary.json').exists() and 'complete' in json.loads((d / 'summary.json').read_text())
    with open(OUT / f'fast_{d.name}.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['task', 'repo', 'kind', 'category', 'prefix_cached', 'check_s', 'elapsed_s', 'worker',
                    'axioms', 'msg_sha12'] + (['prefix_error', 'axioms_unresolved', 'split_how'] if rev2 else []))
        for r in rows:
            w.writerow([r['task'], r['repo'], r['kind'], r['category'], r.get('prefix_cached'), r.get('check_s', ''),
                        r.get('elapsed_s', ''), r.get('worker'), '|'.join(r['axioms']) if r.get('axioms') else
                        ('' if r.get('axioms') is None else 'none'), h(r.get('msg') or r.get('note') or '')]
                       + ([int(bool(r.get('prefix_error'))), int(bool(r.get('axioms_unresolved'))),
                           r.get('split_how', '')] if rev2 else []))
    cats[d.name] = {(r['task'], r['kind']): r['category'] for r in rows}
    if (d / 'summary.json').exists():
        shutil.copy(d / 'summary.json', OUT / f'fast_{d.name}_summary.json')

for ra, rb, name in [('t6a', 't6b', 't6_compare.json'), ('t6a_r2b', 't6b_r2b', 't6_compare_r2b.json')]:
    if ra not in cats or rb not in cats:
        continue
    a, b = cats[ra], cats[rb]
    keys = sorted(set(a) | set(b))
    diffs = [{'task': k[0], 'kind': k[1], 'run1': a.get(k), 'run2': b.get(k)} for k in keys if a.get(k) != b.get(k)]
    dist = {}
    for k in keys:
        dist[a.get(k)] = dist.get(a.get(k), 0) + 1
    (OUT / name).write_text(json.dumps(
        {'n_run1': len(a), 'n_run2': len(b), 'n_common': len(set(a) & set(b)), 'identical': not diffs,
         'n_differences': len(diffs), 'differences': diffs, 'categories_run1': dist}, indent=1))
print('\n'.join(sorted(p.name for p in OUT.iterdir())))

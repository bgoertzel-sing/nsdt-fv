#!/usr/bin/env python3
"""C1: gather what the repository keeps (pod side) into $C1/commit/: build and toolkit tables, per-snapshot extraction
summaries and per-module logs (counts, return codes, times), the checker's rows without any Lean text (baseline:
result, tactic that closed it, tactics tried; T7 is summarised by eval/c1.py t7), the REPL tags, and pod_outputs.sha256:
the SHA-256 of every file the extraction and the stream wrote under $C1/out and $C1/stream (they stay on the pod)."""
import hashlib
import json
import os
import shutil
from pathlib import Path

C1 = Path(os.environ.get('C1', os.path.expanduser('~/c1')))
SNAPS = [l.split('\t')[0] for l in (C1 / 'snapshots.tsv').read_text().splitlines() if l.strip()]


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main():
    cd = C1 / 'commit'
    cd.mkdir(exist_ok=True)
    for f in ('build_times.csv', 'toolkit_builds.csv', 'snapshots.tsv'):
        shutil.copy(C1 / f, cd / f)
    ex = cd / 'extract'
    ex.mkdir(exist_ok=True)
    for s in SNAPS:
        d = ex / s
        d.mkdir(exist_ok=True)
        for f in ('extract_summary.json', 'extract_log.jsonl', 'modules.json', 'build_all.json'):
            if (C1 / 'out' / s / f).exists():
                shutil.copy(C1 / 'out' / s / f, d / f)
        bins = C1 / 'snap' / s / '.ntpbin'
        (d / 'toolkit_binaries.json').write_text(json.dumps(
            {p.name: {'commit': (bins / (p.name + '.commit')).read_text().strip(), 'sha256': sha(p)}
             for p in sorted(bins.iterdir()) if not p.name.endswith('.commit')} if bins.exists() else {}, indent=1))
    (cd / 'repl_tags.json').write_text(json.dumps({p.name: p.read_text().strip()
                                                   for p in sorted((C1 / 'done').glob('repl.*'))}, indent=1))
    rows = C1 / 'check' / 'baseline' / 'rows.jsonl'
    if rows.exists():
        with open(cd / 'baseline_rows.jsonl', 'w') as fo:
            for ln in rows.read_text().splitlines():
                if ln.strip():
                    r = json.loads(ln)
                    fo.write(json.dumps({k: r.get(k) for k in ('job', 'snapshot', 'result', 'closed_by', 'tried',
                                                               'unavailable', 'mode', 'check_s')} |
                                        {'prefix_error': bool(r.get('prefix_error'))}) + '\n')
    for k in ('baseline', 't7'):
        p = C1 / 'check' / k / 'summary.json'
        if p.exists():
            shutil.copy(p, cd / f'check_{k}_summary.json')
    with open(cd / 'pod_outputs.sha256', 'w') as fo:
        for root in ('out', 'stream', 'check', 'jobs'):
            for p in sorted((C1 / root).rglob('*')):
                if p.is_file() and p.suffix not in ('.pkl',):
                    fo.write(f'{sha(p)}  {p.relative_to(C1.parent)}\n')
    print('collected', sum(1 for _ in cd.rglob('*')), 'files')


if __name__ == '__main__':
    main()

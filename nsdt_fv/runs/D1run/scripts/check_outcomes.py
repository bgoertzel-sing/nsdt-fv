#!/usr/bin/env python3
"""D1run: step 0 check outcome of every sample, per stage and arm (pass, fail, prefix_timeout, repl_crash, ...; 'no candidate'
when no proof text was extracted). Offline, reads the committed gens and check rows.
  python3 nsdt_fv/runs/D1run/scripts/check_outcomes.py <step0 dir> <out.json>      (from the repository root)"""
import collections, glob, gzip, json, sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / 'nsdt_fv' / 'c2'))
import c2_lib as L2  # noqa: E402
root, out_path = Path(sys.argv[1]), Path(sys.argv[2])
rows = {}
for l in open(root / 'check' / 'rows.jsonl'):
    r = json.loads(l); rows[r['job']] = r
out = collections.defaultdict(collections.Counter)
for d in sorted(glob.glob(str(root / 'gens' / 'step0.*'))):
    _, sj, s, arm = Path(d).name.split('.')
    for f in sorted(glob.glob(d + '/chunk_*.jsonl.gz')):
        for l in gzip.open(f, 'rt'):
            g = json.loads(l)
            if not g['cand']:
                out[f'{sj} {arm}']['no candidate'] += 1
                continue
            row = rows.get(f"{g['id']}|{L2.cand_hash(g['cand'])}")
            out[f'{sj} {arm}'][row['result'] if row else 'missing'] += 1
res = {k: dict(sorted(v.items())) for k, v in sorted(out.items())}
out_path.write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))

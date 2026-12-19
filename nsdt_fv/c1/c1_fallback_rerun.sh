#!/usr/bin/env bash
# C1: rerun the fallback extractor on snapshots extracted before its last fix (pod side), so that every snapshot's
# fallback output comes from the same fallback_extract.lean. Fixes after the first runs: one process per module
# (modules that cannot be imported together), Lean v4.6 compatibility (initializer call, instance test by class-valued
# type), and the extraction's done marker now requires every module's fallback output to be complete.
# The toolkit modes are not rerun (their done markers stay); their times are kept in mode_times.json, seeded here
# from the first run's summary. Usage: c1_fallback_rerun.sh <snap>...
set -u
C1=${C1:-$HOME/c1}
for snap in "$@"; do
  out=$C1/out/$snap
  [ -f "$out/extract_summary.json" ] || { echo "$snap: not extracted yet"; continue; }
  if [ ! -f "$out/mode_times.json" ]; then
    python3 - "$out" <<'EOF'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
s = json.loads((out / 'extract_summary.json').read_text())
mt = {m: v['wall_s'] for m, v in s['modes'].items() if v.get('extractor') == 'toolkit'}
inv = out / 'invocations.json'
if inv.exists():   # an interrupted earlier run (clean@w1): its time counts towards the toolkit modes' total
    for i in json.loads(inv.read_text()):
        if i.get('note', '').startswith('first run, stopped'):
            mt['interrupted_run_s'] = i['seconds']
(out / 'mode_times.json').write_text(json.dumps(mt, indent=1))
print(out.name, mt)
EOF
  fi
  rm -rf "$out/Fallback" "$C1/done/extract.$snap"
  python3 "$C1/bin/c1_extract.py" "$snap" >> "$C1/logs/extract.$snap.log" 2>&1
  echo "$(date -u +%FT%TZ) $snap fallback rerun done (extract marker: $([ -e "$C1/done/extract.$snap" ] && echo yes || echo no))"
done

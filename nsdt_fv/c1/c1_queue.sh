#!/usr/bin/env bash
# C1 extraction queue (pod side): for each snapshot in order, wait for its build marker, then build the toolkit
# against it (c1_toolkit.sh) and run the extraction (c1_extract.py). Steps with a done marker are skipped, so the
# queue can be relaunched after a pod or container restart. Usage: c1_queue.sh <snap>...
set -u
C1=${C1:-$HOME/c1}
for snap in "$@"; do
  while [ ! -e "$C1/done/build.$snap" ]; do sleep 30; done
  [ -e "$C1/done/toolkit.$snap" ] || bash "$C1/bin/c1_toolkit.sh" "$snap"
  [ -e "$C1/done/extract.$snap" ] || python3 "$C1/bin/c1_extract.py" "$snap" >> "$C1/logs/extract.$snap.log" 2>&1
  echo "$(date -u +%FT%TZ) $snap queue step done (extract marker: $([ -e "$C1/done/extract.$snap" ] && echo yes || echo no))"
done
echo "c1_queue finished $(date -u +%FT%TZ)"

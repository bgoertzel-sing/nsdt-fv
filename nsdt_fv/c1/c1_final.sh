#!/usr/bin/env bash
# C1 final pipeline (pod side), after every snapshot's extraction is done:
#   stream (fresh) -> guard; if the guard raised on wake examples: stream again with those wake obligations dropped
#   -> guard again (the reported run); baseline tactic list (resumes the checker's rows, except clean@w2's, which were
#   computed on the superseded unpatched snapshot); T7 from scratch on the final sample; data card; T7 summary; collect.
set -u
C1=${C1:-$HOME/c1}
cd "$C1/code" || exit 1
export PYTHONPATH=$C1/code
L=$C1/logs
log() { echo "$(date -u +%FT%TZ) $*" >> "$L/c1_final.log"; }
for s in $(cut -f1 "$C1/snapshots.tsv"); do [ -e "$C1/done/extract.$s" ] || { log "missing extract.$s"; exit 1; }; done
rm -f "$C1/stream/guard_drop.json"
log "stream 1"; python3 -m nsdt_fv.eval.c1 stream --fresh > "$L/stream_final1.log" 2>&1 || { log "stream 1 failed"; exit 1; }
log "guard 1"; python3 -m nsdt_fv.eval.c1 guard > "$L/guard_final1.log" 2>&1 || { log "guard 1 failed"; exit 1; }
cp "$C1/commit/guard_summary.json" "$C1/commit/guard_summary_run1.json"
cp "$C1/stream/guard_drop.json" "$C1/commit/guard_drop_run1.json"
n=$(python3 -c "import json;print(len(json.load(open('$C1/stream/guard_drop.json'))['drop_wake']))")
log "guard 1 drop list: $n"
if [ "$n" -gt 0 ]; then
  cp "$C1/commit/stream_summary.json" "$C1/commit/stream_summary_run1.json"
  log "stream 2"; python3 -m nsdt_fv.eval.c1 stream > "$L/stream_final2.log" 2>&1 || { log "stream 2 failed"; exit 1; }
  log "guard 2"; python3 -m nsdt_fv.eval.c1 guard > "$L/guard_final2.log" 2>&1 || { log "guard 2 failed"; exit 1; }
fi
# baseline: drop rows of the superseded clean@w2 snapshot, then resume
python3 - <<'EOF'
import json, os
p = os.path.expanduser('~/c1/check/baseline/rows.jsonl')
rows = [l for l in open(p) if l.strip()]
keep = [l for l in rows if json.loads(l)['snapshot'] != 'clean@w2']
open(p + '.before_clean_w2_redo', 'w').writelines(rows)
open(p, 'w').writelines(keep)
print('baseline rows kept', len(keep), 'of', len(rows))
EOF
log "baseline"; python3 "$C1/bin/c1_check.py" --jobs "$C1/jobs/baseline.jsonl" --out "$C1/check/baseline" --workers 6 >> "$L/check_baseline_final.log" 2>&1
mkdir -p "$C1/check/superseded"; [ -d "$C1/check/t7" ] && mv "$C1/check/t7" "$C1/check/superseded/t7_before_$(date -u +%H%M%S)"
log "t7"; python3 "$C1/bin/c1_check.py" --jobs "$C1/jobs/t7.jsonl" --out "$C1/check/t7" --workers 4 >> "$L/check_t7_final.log" 2>&1
log "card"; python3 -m nsdt_fv.eval.c1 card > "$L/card.log" 2>&1
log "t7 summary"; python3 -m nsdt_fv.eval.c1 t7 > "$L/t7.log" 2>&1
log "collect"; python3 "$C1/bin/c1_collect.py" >> "$L/c1_final.log" 2>&1
log "done"

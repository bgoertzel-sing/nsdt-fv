#!/usr/bin/env bash
# pop-os side: every 30 minutes, post a content-based progress line for the C3 order to the hive (hive-task progress),
# built from the pod's driver logs and done markers (which unit runs, which are done, checks done, latest log line).
# Once the G1 report exists on the pod (~/c3/g1/done/report), it also posts the G1 numbers from c2_report.json once
# (marker $G1POSTED). Ends (so that the hive's supervisor, seeing no more progress, wakes the worker) when the pod's
# queue is no longer running without having finished (post 'QUEUE STOPPED'), or when ~/c3/done/final exists (runs
# c3_collect.sh, posts 'PIPELINE FINISHED'). Stops when $STOP exists. Each post is also appended to $LOG.
set -u
here=$(cd "$(dirname "$0")" && pwd)
TASK=t-2026-12-20-nsdt-fv-c3
STOP=${STOP:-./progress.stop}; LOG=${LOG:-./progress.log}; G1POSTED=${G1POSTED:-./g1.posted}
HT=/opt/hive/agent-adapter/openclaw/hive-task
while [ ! -e "$STOP" ]; do
  for i in $(seq 1 180); do [ -e "$STOP" ] && break; sleep 10; done
  [ -e "$STOP" ] && break
  st=$(timeout 120 bash $here/../c0/jhssh.sh 'cd ~/c3; q=$(grep -h "UNIT .* start\|G1\|queue done" logs/queue.driver.log 2>/dev/null | tail -1); cl=$(f=$(ls -t g1/logs/*.log run/logs/*.log 2>/dev/null | grep -v "check\.\|report" | head -1); [ -n "$f" ] && grep -h "^  call \|epoch .* step\|^epoch" $f | tail -1 | sed "s|^|$(basename $f .log): |"); g=$(ls g1/done 2>/dev/null | tr "\n" " "); r=$(ls run/done 2>/dev/null | grep -c "^gen\."); rt=$(ls run/done 2>/dev/null | grep -c "^train\."); rc=$(ls run/done 2>/dev/null | grep -c "^check\."); c=$(tail -1 logs/checkloop.driver.log 2>/dev/null); echo "queue: $q, latest: $cl | G1 done markers: $g | C3: $rt of 16 trainings, $r of 34 evaluations generated, $rc checked | checkloop: $c | volume $(df --output=pcent ~ | tail -1)"' 2>&1 | tail -1)
  msg="Automatic status (pop-os watcher, every 30 min; the worker reviews and reports separately): $st"
  echo "$(date -u +%FT%TZ) $msg" >> "$LOG"
  $HT progress $TASK "$msg" >> "$LOG" 2>&1
  if [ ! -e "$G1POSTED" ]; then
    g1=$(timeout 120 bash $here/../c0/jhssh.sh '[ -e ~/c3/g1/done/report ] && ~/c2/venv/bin/python -c "
import json
r = json.load(open(\"/home/jovyan/c3/g1/commit/c2_report.json\"))
g = r[\"g1\"].get(\"qwen3-1.7b\", {})
u = {k: (round(v.get(\"pass8_stage_avg\") or 0, 3), v.get(\"solved\"), (v.get(\"budget\") or {}).get(\"answer_cut\")) for k, v in r[\"units\"].items() if \"__B\" in k and \"train\" not in k}
print(\"G1 checkpoint (automatic extract of ~/c3/g1/commit/c2_report.json; the worker posts the reading): units (pass@8 stage average, solved of 160, answer-cut share):\", u, \"| G1:\", {k: g.get(k) for k in (\"best_frozen\", \"best_b6_mode\", \"difference_stage_avg\", \"ci95_stage_avg\", \"difference_pooled\", \"ci95_pooled\", \"passes\")}, \"| g1_passes:\", r.get(\"g1_passes\"))
"' 2>&1 | tail -1)
    if echo "$g1" | grep -q "G1 checkpoint"; then
      $HT progress $TASK "$g1" >> "$LOG" 2>&1 && touch "$G1POSTED"
      echo "$(date -u +%FT%TZ) $g1" >> "$LOG"
    fi
  fi
  end=$(timeout 120 bash $here/../c0/jhssh.sh 'if [ -e ~/c3/done/final ]; then echo FINAL; elif pgrep -f "^bash /home/jovyan/c3/bin/c3_queue.sh" >/dev/null || [ -e ~/c3/run/done/queue ]; then echo RUNNING; else echo "STOPPED $(tail -2 ~/c3/logs/queue.driver.log | tr "\n" " ")"; fi' 2>&1 | tail -1)
  case "$end" in
    FINAL*) bash $here/c3_collect.sh >> "$LOG" 2>&1
            $HT progress $TASK "PIPELINE FINISHED on the pod (c3_final.sh done, outputs collected into runs/C3). The worker writes the report next; until then no automatic posts." >> "$LOG" 2>&1; break ;;
    STOPPED*) $HT progress $TASK "QUEUE STOPPED on the pod before finishing: $end. Automatic posts end here; the worker resumes from the done markers." >> "$LOG" 2>&1; break ;;
  esac
done
echo "$(date -u +%FT%TZ) progress watcher stopped" >> "$LOG"

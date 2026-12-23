#!/usr/bin/env bash
# N2 watcher, pop-os side (order t-2026-12-23-nsdt-fv-n2-g1-retry). Every 5 minutes a pod check over jhssh.sh (which
# retries a failed connect 3 times); every 30 minutes a one-line check-in to the hive (counts only: units, ids and
# samples generated, candidates checked, latest log line; no pass rates). Milestone posts once each: 'B6 EVALUATED'
# (both B6 units generated and checked), 'B0/B1 HALF DONE' (quarter 2 of both generated). It posts and EXITS (so the
# worker is woken) when: the pod is unreachable for 3 checks in a row (~15 min, 'POD UNREACHABLE'); the queue process
# is gone without ~/n2/g1/done/queue ('QUEUE STOPPED'); the newest generation/training log or the check rows have not
# changed for 45 minutes while work is pending ('STALLED'); or all checks are done ('PIPELINE FINISHED').
# Stop: touch ./watch.stop (run from runs/N2/popos). Log: ./watch.log. Pid in ./watch.pid.
set -u
here=$(cd "$(dirname "$0")" && pwd); J="bash $here/../c0/jhssh.sh"
TASK=t-2026-12-23-nsdt-fv-n2-g1-retry; HT=/opt/hive/agent-adapter/openclaw/hive-task
STOP=./watch.stop; LOG=./watch.log
echo $$ > watch.pid
ts() { date -u +%FT%TZ; }
post() { for a in 1 2 3 4 5; do timeout 300 $HT progress $TASK "$1" >> $LOG 2>&1 && return 0; sleep 60; done; echo "$(ts) post FAILED" >> $LOG; }
fails=0; tick=0
echo "$(ts) watcher start pid $$" >> $LOG
while [ ! -e $STOP ]; do
  st=$(timeout 150 $J 'cd ~/n2 && S=$(/home/jovyan/c2/venv/bin/python bin/n2_units.py status 2>/dev/null | tr "\n" ";"); q=$(grep -h "UNIT\|queue" logs/queue.driver.log 2>/dev/null | tail -1); f=$(ls -t g1/logs/*.log logs/prep.log 2>/dev/null | grep -v "check\." | head -1); l=$( [ -n "$f" ] && grep -ah "call \|epoch\|step" $f | tail -1 | cut -c1-120); ga=$(( $(date +%s) - $(stat -c %Y $f 2>/dev/null || date +%s) )); cr=$(ls -t g1/check/*/rows.jsonl 2>/dev/null | head -1); ca=$(( $(date +%s) - $(stat -c %Y $cr 2>/dev/null || date +%s) )); qr=$(ps -eo args | grep -c "^bash /home/jovyan/n2/bin/n2_queue.sh"); cl=$(ps -eo args | grep -c "^bash /home/jovyan/n2/bin/n2_checkloop.sh"); pend=$(for d in g1/gens/*/; do [ -d $d ] && [ ! -e g1/done/check.$(basename $d) ] && echo x; done | wc -l); echo "OK|$qr|$cl|$ga|$ca|$pend|$([ -e g1/done/queue ] && echo Q)$([ -e done/checks ] && echo C)$([ -e g1/done/check.qwen3-1.7b__B6__curated ] && [ -e g1/done/check.qwen3-1.7b__B6__retrieved ] && echo 6)$([ -e g1/done/gen.qwen3-1.7b__B0__curated.q2 ] && [ -e g1/done/gen.qwen3-1.7b__B1__retrieved.q2 ] && echo H)|queue: $q | $(basename $f .log): $l | $S | checkloop running: $cl | volume $(df --output=pcent ~ | tail -1)"' 2>&1 | grep "^OK|" | tail -1)
  if [ -z "$st" ]; then
    fails=$((fails+1)); echo "$(ts) pod check failed ($fails)" >> $LOG
    if [ $fails -ge 3 ]; then post "$(ts) POD UNREACHABLE: 3 pod checks over SSH (each retried 3 times) failed in ~15 min. Watcher exits; the worker checks whether the pod is really down."; break; fi
  else
    fails=0
    IFS='|' read -r _ qr cl ga ca pend flags line <<< "$st"
    echo "$(ts) $st" >> $LOG
    case "$flags" in *C*) post "$(ts) PIPELINE FINISHED on the pod: all N2 generation and checks done. The worker collects and writes the report next."; break ;; esac
    if [ "$qr" = "0" ] && [[ "$flags" != *Q* ]]; then post "$(ts) QUEUE STOPPED on the pod before finishing: $line. Watcher exits; the worker resumes from the done markers."; break; fi
    if [ "$cl" = "0" ] && [[ "$flags" != *C* ]]; then post "$(ts) CHECK LOOP STOPPED on the pod with checks pending: $line. Watcher exits; the worker restarts it."; break; fi
    if [[ "$flags" != *Q* ]] && [ "$ga" -gt 2700 ]; then post "$(ts) STALLED: the newest generation/training log has not changed for $((ga/60)) min. $line. Watcher exits."; break; fi
    if [ "$pend" -gt 0 ] && [ "$ca" -gt 2700 ] && [[ "$flags" == *Q* ]]; then post "$(ts) STALLED: check rows unchanged for $((ca/60)) min with $pend units pending. Watcher exits."; break; fi
    if [[ "$flags" == *6* ]] && [ ! -e b6.posted ]; then post "$(ts) MILESTONE B6 EVALUATED: B6 trained and both context modes generated and checked; B0/B1 next. $line" && touch b6.posted; fi
    if [[ "$flags" == *H* ]] && [ ! -e half.posted ]; then post "$(ts) MILESTONE B0/B1 HALF DONE: quarters 1-2 of both frozen arms generated. $line" && touch half.posted; fi
    if [ $((tick % 6)) -eq 0 ]; then post "Check-in (automatic, every 30 min): $line"; fi
  fi
  tick=$((tick+1))
  for i in $(seq 1 30); do [ -e $STOP ] && break; sleep 10; done
done
echo "$(ts) watcher stopped" >> $LOG; rm -f watch.pid

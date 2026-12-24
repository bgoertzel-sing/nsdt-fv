#!/usr/bin/env bash
# N3 watcher, pop-os side (order t-2026-12-24-nsdt-fv-n3-forgetting; N2's n2_watch.sh for ~/n3). Every 5 minutes a pod
# check over jhssh.sh (which retries a failed connect 3 times); every 30 minutes a one-line check-in to the hive (counts
# only: units, ids and samples generated, candidates checked, latest log line; no pass rates). Milestone posts once
# each: 'SEED 1 DONE' and 'SEED 2 DONE' (every unit of the seed generated and checked). It posts and EXITS when: the
# pod is unreachable for 3 checks in a row (~15 min, 'POD UNREACHABLE'); the queue process is gone without
# ~/n3/run/done/queue ('QUEUE STOPPED'); the check loop is gone with checks pending; the newest generation/training log
# or the check rows have not changed for 45 minutes while work is pending ('STALLED'); or all checks are done
# ('PIPELINE FINISHED'). Stop: touch ./watch.stop (run from runs/N3/popos). Log: ./watch.log. Pid in ./watch.pid.
set -u
here=$(cd "$(dirname "$0")" && pwd); J="bash $here/../c0/jhssh.sh"
TASK=t-2026-12-24-nsdt-fv-n3-forgetting; HT=/opt/hive/agent-adapter/openclaw/hive-task
STOP=./watch.stop; LOG=./watch.log
echo $$ > watch.pid
ts() { date -u +%FT%TZ; }
post() { for a in 1 2 3 4 5; do timeout 300 $HT progress $TASK "$1" >> $LOG 2>&1 && return 0; sleep 60; done; echo "$(ts) post FAILED" >> $LOG; }
fails=0; tick=0
echo "$(ts) watcher start pid $$" >> $LOG
while [ ! -e $STOP ]; do
  st=$(timeout 150 $J 'cd ~/n3 && S=$(/home/jovyan/c2/venv/bin/python bin/n3_units.py status 2>/dev/null | sed "s/qwen3-1.7b__//" | tr "\n" ";"); q=$(grep -h "UNIT\|queue\|seed" logs/queue.driver.log 2>/dev/null | tail -1); f=$(ls -t run/logs/*.log 2>/dev/null | grep -v "check\." | head -1); l=$( [ -n "$f" ] && grep -ah "call \|epoch\|step\|chunk" $f | tail -1 | cut -c1-120); ga=$(( $(date +%s) - $(stat -c %Y $f 2>/dev/null || date +%s) )); cr=$(ls -t run/check/*/rows.jsonl 2>/dev/null | head -1); ca=$(( $(date +%s) - $(stat -c %Y $cr 2>/dev/null || date +%s) )); qr=$(ps -eo args | grep -c "^bash /home/jovyan/n3/bin/n3_queue.sh"); cl=$(ps -eo args | grep -c "^bash /home/jovyan/n3/bin/n3_checkloop.sh"); pend=$(for d in run/gens/*/; do [ -d $d ] && [ ! -e run/done/check.$(basename $d) ] && echo x; done | wc -l); s1=$(ls run/done/check.qwen3-1.7b__B2-seed1__s0* 2>/dev/null | wc -l); s2=$(ls run/done/check.qwen3-1.7b__B2-seed2__s0* 2>/dev/null | wc -l); echo "OK|$qr|$cl|$ga|$ca|$pend|$([ -e run/done/queue ] && echo Q)$([ -e done/checks ] && echo C)$([ $s1 -ge 8 ] && echo 1)$([ $s2 -ge 8 ] && echo 2)|queue: $q | $(basename $f .log): $l | $S | checkloop running: $cl | volume $(df --output=pcent ~ | tail -1)"' 2>&1 | grep "^OK|" | tail -1)
  if [ -z "$st" ]; then
    fails=$((fails+1)); echo "$(ts) pod check failed ($fails)" >> $LOG
    if [ $fails -ge 3 ]; then post "$(ts) POD UNREACHABLE: 3 pod checks over SSH (each retried 3 times) failed in ~15 min. Watcher exits; the worker checks whether the pod is really down."; break; fi
  else
    fails=0
    IFS='|' read -r _ qr cl ga ca pend flags line <<< "$st"
    echo "$(ts) $st" >> $LOG
    case "$flags" in *C*) post "$(ts) PIPELINE FINISHED on the pod: all N3 generation and checks done. The worker collects and writes the report next."; break ;; esac
    if [ "$qr" = "0" ] && [[ "$flags" != *Q* ]]; then post "$(ts) QUEUE STOPPED on the pod before finishing: $line. Watcher exits; the worker resumes from the done markers."; break; fi
    if [ "$cl" = "0" ] && [[ "$flags" != *C* ]]; then post "$(ts) CHECK LOOP STOPPED on the pod with checks pending: $line. Watcher exits; the worker restarts it."; break; fi
    if [[ "$flags" != *Q* ]] && [ "$ga" -gt 2700 ]; then post "$(ts) STALLED: the newest generation/training log has not changed for $((ga/60)) min. $line. Watcher exits."; break; fi
    if [ "$pend" -gt 0 ] && [ "$ca" -gt 2700 ] && [[ "$flags" == *Q* ]]; then post "$(ts) STALLED: check rows unchanged for $((ca/60)) min with $pend units pending. Watcher exits."; break; fi
    if [[ "$flags" == *1* ]] && [ ! -e seed1.posted ]; then post "$(ts) MILESTONE SEED 1 DONE: all 8 stages of training seed 1 trained, generated and checked (counts only; the worker posts seed 1's numbers). Seed 2 runs whatever seed 1 shows. $line" && touch seed1.posted; fi
    if [[ "$flags" == *2* ]] && [ ! -e seed2.posted ]; then post "$(ts) MILESTONE SEED 2 DONE: all 8 stages of training seed 2 trained, generated and checked. $line" && touch seed2.posted; fi
    if [ $((tick % 6)) -eq 0 ]; then post "Check-in (automatic, every 30 min): $line"; fi
  fi
  tick=$((tick+1))
  for i in $(seq 1 30); do [ -e $STOP ] && break; sleep 10; done
done
echo "$(ts) watcher stopped" >> $LOG; rm -f watch.pid

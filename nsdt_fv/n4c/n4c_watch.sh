#!/usr/bin/env bash
# N4C watcher, pop-os side (run from the repository root; state in $N4C_LOCAL, outside the repository). Once a minute,
# over rpssh.sh: GPU utilisation and memory, whether n4c_queue.sh runs, the done markers, the last UNIT line; one line
# per minute in $N4C_LOCAL/watch.log (this is the pod log's source for unit times, use and idle time). Wakes the worker
# (a one-shot OpenClaw agent turn) when a unit ends or fails, when the queue stops without run/done/queue, when the GPU
# has been idle (0% utilisation) for 10 minutes in a row, when the pod is unreachable 3 minutes in a row, and at the
# time guard. A finished unit is first copied off and passed to Ilya's pod for checks (n4c_sync.sh). Every 30 minutes a
# one-line check-in to the hive. Time guard: at 10.5 h after the first login ($N4C_LOCAL/first_login) with the queue not
# done it writes /workspace/n4c/queue.stop (the running unit finishes, no new one starts) so that copying fits in 12 h.
# Stop: touch $N4C_LOCAL/watch.stop.
set -u
L=${N4C_LOCAL:-/home/openclaw/research-agent/projects/nsdt-fv/artifacts/N4C}
RP="bash nsdt_fv/n4c/rpssh.sh"; SR=/workspace/n4c
TASK=t-2026-12-26-nsdt-fv-n4c-pilot-8b; HT=/opt/hive/agent-adapter/openclaw/hive-task
LOG=$L/watch.log; STOP=$L/watch.stop
ts() { date -u +%FT%TZ; }
lastwake=0
wake() {  # one-shot agent turn for the worker; at most one per 5 minutes (later events are folded into the next)
  local now; now=$(date +%s)
  echo "$(ts) WAKE: $1" >> $LOG
  if [ $((now - lastwake)) -lt 300 ]; then echo "$(ts) (wake folded)" >> $LOG; pending="${pending:-} $1"; return; fi
  lastwake=$now
  timeout 60 openclaw cron add --name "n4c-wake-$now" --at 1m --delete-after-run --no-deliver \
    --message "Hive task $TASK (nsdt-fv N4C, 8B pilot on the rented A100): watcher event at $(ts): $1 ${pending:-}. Resume per /home/openclaw/research-agent/projects/nsdt-fv/N4C_STATE.md, section 'On resume'; the watcher log is $LOG." >> $L/wake.log 2>&1 \
    || echo "$(ts) wake FAILED" >> $LOG
  pending=""
}
post() { ( timeout 300 $HT progress $TASK "$1" >> $L/post.log 2>&1 || echo "$(ts) post failed" >> $LOG ) & }
echo $$ > $L/watch.pid
echo "$(ts) watcher start pid $$" >> $LOG
fails=0; idle=0; idlewoke=0; prev=""; stopped=0; guard=0; tick=0
while [ ! -e $STOP ]; do
  st=$(timeout 90 $RP "cd $SR 2>/dev/null; echo \"OK|\$(nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader,nounits | head -1 | tr -d ' ')|\$(pgrep -fc 'n4c_queue.sh')|\$(ls run/done 2>/dev/null | tr '\n' ' ')|\$([ -e logs/queue.driver.log ] && echo L)|\$(grep -h 'UNIT\|queue\|order' logs/queue.driver.log 2>/dev/null | tail -1)\"" 2>/dev/null | grep '^OK|' | tail -1)
  if [ -z "$st" ]; then
    fails=$((fails+1)); echo "$(ts) pod check failed ($fails)" >> $LOG
    [ $fails -eq 3 ] && wake "rented pod unreachable over SSH for 3 checks in a row"
  else
    fails=0
    IFS='|' read -r _ gpu qr dn ql last <<< "$st"
    util=${gpu%%,*}; echo "$(ts) gpu=$gpu queue=$qr done=[$dn] last=$last" >> $LOG
    if [ "$dn" != "$prev" ]; then
      new=$(comm -13 <(echo $prev | tr ' ' '\n' | sort) <(echo $dn | tr ' ' '\n' | sort) | tr '\n' ' ')
      bash nsdt_fv/n4c/n4c_sync.sh >> $L/sync.log 2>&1; src=$?
      [ -n "$new" ] && wake "unit(s) finished: $new; copied off and synced to Ilya's pod, sync rc $src; last line: $last"
      prev=$dn
    fi
    if [ "$ql" = "L" ] && [ "${qr:-0}" = "0" ] && [[ " $dn " != *" queue "* ]]; then
      [ $stopped -eq 0 ] && wake "QUEUE NOT RUNNING and not finished; last line: $last"; stopped=1
    else stopped=0; fi
    if [ "${util:-0}" = "0" ]; then idle=$((idle+1)); else idle=0; idlewoke=0; fi
    if [ $idle -ge 10 ] && [ $idlewoke -eq 0 ]; then wake "GPU idle (0%) for 10 minutes; queue running=$qr; done=[$dn]"; idlewoke=1; fi
    if [ -s $L/first_login ] && [ $guard -eq 0 ] && [[ " $dn " != *" queue "* ]]; then
      el=$(( $(date +%s) - $(date -d "$(cat $L/first_login)" +%s) ))
      if [ $el -ge 37800 ]; then $RP "touch $SR/queue.stop"; guard=1; wake "TIME GUARD: 10.5 h since first login; queue.stop written, the running unit finishes"; fi
    fi
    if [ $((tick % 30)) -eq 29 ]; then post "Check-in (automatic, every 30 min): rented pod GPU $gpu (util %, MiB), queue running $qr; done: $dn; last: $last"; fi
  fi
  tick=$((tick+1))
  for i in 1 2 3 4 5 6; do [ -e $STOP ] && break; sleep 10; done
done
echo "$(ts) watcher stopped" >> $LOG; rm -f $L/watch.pid

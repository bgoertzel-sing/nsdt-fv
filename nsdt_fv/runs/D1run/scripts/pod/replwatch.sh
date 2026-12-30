#!/bin/bash
# D1run recovery: memory watchdog for the step 0 check. One Lean REPL on capless-lean@w2 grew to ~60 GB at 23:27Z and pinned the
# container at its 64 GiB limit (the same state very likely took the pod down at 15:50Z and 23:09Z). A REPL over 12 GiB RSS, or
# the largest REPL while the container is over 85 % of its limit, is killed; n2_check records that job as repl_crash
# (a non-pass, like a timeout; its existing rule) and goes on. Every kill is logged. Runs until ~/d1s0/recover/check4.done exists.
L=~/d1s0/recover/replwatch.log; CAP=$((12*1024*1024)); MAX=$(cat /sys/fs/cgroup/memory.max)
echo "start $(date -u +%FT%TZ) cap_kB=$CAP max=$MAX" >> $L
while [ ! -e ~/d1s0/recover/check4.done ]; do
  big=0; bigp=
  for p in /proc/[0-9]*; do
    [ "$(cat $p/comm 2>/dev/null)" = repl ] || continue
    r=$(awk '/VmRSS/{print $2}' $p/status 2>/dev/null); [ -n "$r" ] || continue
    pid=${p#/proc/}
    if [ "$r" -gt "$CAP" ]; then kill -9 $pid && echo "$(date -u +%FT%TZ) killed $pid rss_kB=$r cwd=$(readlink $p/cwd) (over cap)" >> $L; continue; fi
    [ "$r" -gt "$big" ] && { big=$r; bigp=$pid; }
  done
  cur=$(cat /sys/fs/cgroup/memory.current)
  if [ -n "$bigp" ] && [ "$cur" -gt $((MAX/100*85)) ]; then kill -9 $bigp && echo "$(date -u +%FT%TZ) killed $bigp rss_kB=$big cur=$cur (container over 85 %)" >> $L; fi
  sleep 2
done
echo "end $(date -u +%FT%TZ)" >> $L

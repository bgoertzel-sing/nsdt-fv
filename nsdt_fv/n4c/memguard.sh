#!/usr/bin/env bash
# N4C copy of N4B's memguard.sh (paths ~/n4c): kill any Lean REPL whose RSS exceeds REPL_RSS_MAX_KB (default 16 GiB), so
# one runaway REPL cannot OOM-kill the container (memory.max 64 GiB, memory.oom.group=1); the checker records the row
# as repl_crash (non-pass). Stop: touch ~/n4c/memguard.stop
LIM=${REPL_RSS_MAX_KB:-16777216}
LOG=~/n4c/logs/memguard.log
echo "$(date -u +%FT%TZ) memguard start pid $$ limit_kb $LIM" >> $LOG
while [ ! -e ~/n4c/memguard.stop ]; do
  ps -eo pid=,rss=,etimes=,args= | awk -v L=$LIM '$4 ~ /build\/bin\/repl$/ && $2 > L {print $1, $2, $3, $4}' | while read pid rss et cmd; do
    kill -9 "$pid" 2>/dev/null && echo "$(date -u +%FT%TZ) killed repl pid $pid rss_kb $rss etimes $et $cmd cg_current $(cat /sys/fs/cgroup/memory.current) checking $(pgrep -af 'n2_check.py' | grep -o 'check/[^ ]*/jobs.jsonl' | tr '\n' ' ')" >> $LOG
  done
  sleep 2
done
echo "$(date -u +%FT%TZ) memguard stopped" >> $LOG

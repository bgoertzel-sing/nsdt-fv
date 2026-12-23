#!/usr/bin/env bash
# N2 copy of C3's memguard.sh (paths ~/n2). C3 emergency guard: the container has memory.max 64 GiB with memory.oom.group=1, so one runaway Lean REPL
# reaching the limit OOM-kills the whole container. Kill any REPL whose RSS exceeds REPL_RSS_MAX_KB (default 16 GiB);
# c2_check.py then sees the REPL exit and records the row as repl_crash (non-pass). Stop: touch ~/n2/memguard.stop
LIM=${REPL_RSS_MAX_KB:-16777216}
LOG=~/n2/logs/memguard.log
echo "$(date -u +%FT%TZ) memguard start pid $$ limit_kb $LIM" >> $LOG
while [ ! -e ~/n2/memguard.stop ]; do
  ps -eo pid=,rss=,etimes=,args= | awk -v L=$LIM '$4 ~ /build\/bin\/repl$/ && $2 > L {print $1, $2, $3, $4}' | while read pid rss et cmd; do
    kill -9 "$pid" 2>/dev/null && echo "$(date -u +%FT%TZ) killed repl pid $pid rss_kb $rss etimes $et $cmd cg_current $(cat /sys/fs/cgroup/memory.current) checking $(pgrep -af 'n2_check.py' | grep -o 'check/[^ ]*/jobs.jsonl' | tr '\n' ' ')" >> $LOG
  done
  sleep 2
done
echo "$(date -u +%FT%TZ) memguard stopped" >> $LOG

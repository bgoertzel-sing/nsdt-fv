#!/bin/bash
# D1run recovery: memory trace of the container (persists on ~ across a restart). Every 15 s for 4 h.
O=~/d1s0/recover/mem.log
for i in $(seq 1 960); do
  r=0; n=0
  for p in /proc/[0-9]*; do c=$(tr '\0' ' ' < $p/cmdline 2>/dev/null); case "$c" in *"/bin/repl"*) n=$((n+1)); r=$((r+$(awk '/VmRSS/{print $2}' $p/status 2>/dev/null || echo 0)));; esac; done
  echo "$(date -u +%FT%TZ) cur=$(( $(cat /sys/fs/cgroup/memory.current)/1048576 ))M peak=$(( $(cat /sys/fs/cgroup/memory.peak 2>/dev/null || echo 0)/1048576 ))M max=$(( $(cat /sys/fs/cgroup/memory.max)/1048576 ))M repl_n=$n repl_rss=$((r/1024))M oom=$(grep -E '^oom_kill ' /sys/fs/cgroup/memory.events | cut -d' ' -f2)" >> $O
  sleep 15
done

#!/usr/bin/env bash
# N4A pod queue (CPU only): runs pod_try.sh for each line of $N4A/queue.tsv (name url subdir commit Module), one at a
# time (so build times are not shared), skipping candidates whose result has both steps done. After each candidate the
# snapshot's dependency packages (.lake/packages, mostly Mathlib oleans) and the downloaded Mathlib cache archives are
# removed when the PVC has less than KEEP_FREE_G free, so that ten Mathlib versions fit; the results stay.
# A watchdog kills any 'lean' process above LEAN_RSS_G GiB RSS (the container's memory.oom.group=1 would otherwise kill
# every process of the pod, keep-alive included). Stop: touch $N4A/queue.stop. Log: $N4A/logs/queue.log.
#   setsid nohup bash ~/n4a/bin/pod_queue.sh >> ~/n4a/logs/queue.log 2>&1 < /dev/null &
set -u
N4A=${N4A:-$HOME/n4a}
KEEP_FREE_G=${KEEP_FREE_G:-70}
LEAN_RSS_G=${LEAN_RSS_G:-24}
# CPU set for the builds (the pod has a 12-CPU quota; 0-7 leaves 4 CPUs for another agent's jobs on the same pod).
N4A_CPUS=${N4A_CPUS:-0-7}
[ -n "$N4A_CPUS" ] && command -v taskset >/dev/null && taskset -a -p -c "$N4A_CPUS" $$ >/dev/null
ts() { date -u +%FT%TZ; }
( while [ ! -e "$N4A/queue.stop" ] && [ ! -e "$N4A/queue.finished" ]; do
    ps -eo pid=,rss=,comm= | awk -v lim=$((LEAN_RSS_G*1024*1024)) '$3=="lean" && $2>lim {print $1, $2}' | while read -r pid rss; do
      echo "$(ts) watchdog: kill lean pid $pid rss_kb $rss" >> "$N4A/logs/watchdog.log"; kill -9 "$pid"; done
    sleep 10
  done ) &
echo "$(ts) queue start pid $$"
rm -f "$N4A/queue.finished"
while IFS=$'\t' read -r name url sub commit mod; do
  [ -z "$name" ] && continue; case "$name" in \#*) continue ;; esac
  [ -e "$N4A/queue.stop" ] && { echo "$(ts) stop file"; break; }
  if [ -e "$N4A/done/$name.build" ] && [ -e "$N4A/done/$name.extract" ]; then echo "$(ts) skip $name"; continue; fi
  echo "$(ts) start $name $commit $mod"
  bash "$N4A/bin/pod_try.sh" "$name" "$url" "$sub" "$commit" "$mod" > "$N4A/logs/$name.try.log" 2>&1
  echo "$(ts) end $name rc=$? $(tail -1 "$N4A/logs/$name.try.log" | cut -c1-400)"
  free_g=$(df -BG --output=avail "$HOME" | tail -1 | tr -dc 0-9)
  if [ "$free_g" -lt "$KEEP_FREE_G" ]; then
    du -sh "$N4A/snap/$name/$sub/.lake/packages" 2>/dev/null
    rm -rf "$N4A/snap/$name/$sub/.lake/packages"; find "$HOME/.cache/mathlib" -maxdepth 1 -name '*.ltar' -delete 2>/dev/null
    echo "$(ts) cleaned $name packages (free was ${free_g}G, now $(df -BG --output=avail "$HOME" | tail -1 | tr -d ' '))"
  fi
done < "$N4A/queue.tsv"
touch "$N4A/queue.finished"
echo "$(ts) queue finished"

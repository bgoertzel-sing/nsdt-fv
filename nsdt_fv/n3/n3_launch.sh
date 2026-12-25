#!/usr/bin/env bash
# N3 pop-os launcher (one-shot): waits for ~/n3/done/prep on the pod; launches the GPU queue and the check loop only if
# the L1 guard passed on every stage's training set (~/n3/prep/guard.json "passes": true) AND the N_PLAN amendment
# (section 4a) is committed in this worktree (A1: amendment before the first training step); then starts the watcher.
# Run from runs/N3/popos. Log: ./launch.log
set -u
here=$(cd "$(dirname "$0")" && pwd); J="bash $here/../c0/jhssh.sh"
HT=/opt/hive/agent-adapter/openclaw/hive-task; TASK=t-2026-12-24-nsdt-fv-n3-forgetting
ts() { date -u +%FT%TZ; }
git -C "$here" log --format='%h %cI %s' -1 -- ../../docs/N_PLAN.md | grep -q "N3 amendment" || { echo "$(ts) N_PLAN amendment not committed; not launching" >> launch.log; exit 1; }
for i in $(seq 1 240); do
  s=$(timeout 90 $J '[ -e ~/n3/done/prep ] && echo PREPDONE; ps -eo args | grep -c "^/home/jovyan/c2/venv/bin/python /home/jovyan/n3/bin/n3_prep.py"' 2>/dev/null | tr '\n' ' ')
  echo "$(ts) $s" >> launch.log
  case "$s" in *PREPDONE*) break ;; esac
  case "$s" in "0 "|"0") echo "$(ts) prep not running and not done" >> launch.log; $HT progress $TASK "$(ts) n3_prep stopped without its done marker; queue NOT launched. Worker to inspect ~/n3/logs/prep.log." >> launch.log 2>&1; exit 1 ;; esac
  sleep 30
done
g=$(timeout 90 $J '/home/jovyan/c2/venv/bin/python -c "import json;g=json.load(open(\"/home/jovyan/n3/prep/guard.json\"));print(\"GUARD\", g[\"passes\"], {s: (v[\"passes\"], v[\"n1_rule_raised\"], v[\"lean_guard_raised\"], v[\"n_containments\"]) for s, v in g[\"stages\"].items()})"' 2>&1 | grep GUARD)
echo "$(ts) $g" >> launch.log
case "$g" in
  "GUARD True"*)
    timeout 90 $J 'cd ~/n3 && setsid nohup bash /home/jovyan/n3/bin/n3_queue.sh >> /home/jovyan/n3/logs/queue.driver.log 2>&1 < /dev/null & sleep 1; cd ~/n3 && setsid nohup bash /home/jovyan/n3/bin/n3_checkloop.sh >> /home/jovyan/n3/logs/checkloop.driver.log 2>&1 < /dev/null & sleep 2; ps -eo pid,args | grep "^ *[0-9]* bash /home/jovyan/n3/bin/n3_"' >> launch.log 2>&1
    echo "$(ts) launched" >> launch.log
    setsid nohup bash $here/n3_watch.sh > /dev/null 2>&1 < /dev/null &
    echo "$(ts) watcher started" >> launch.log ;;
  *) $HT progress $TASK "$(ts) L1 guard on a stage's training set did not pass ($g); queue NOT launched. Worker to inspect ~/n3/prep/guard.json." >> launch.log 2>&1 ;;
esac

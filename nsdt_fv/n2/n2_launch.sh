#!/usr/bin/env bash
# N2 pop-os launcher (one-shot): waits for ~/n2/done/prep on the pod; launches the GPU queue and the check loop only if
# the L1 guard on the final training set passed (~/n2/prep/guard.json "passes": true), then starts the watcher.
# Run from runs/N2/popos. Log: ./launch.log
set -u
here=$(cd "$(dirname "$0")" && pwd); J="bash $here/../c0/jhssh.sh"
HT=/opt/hive/agent-adapter/openclaw/hive-task; TASK=t-2026-12-23-nsdt-fv-n2-g1-retry
ts() { date -u +%FT%TZ; }
for i in $(seq 1 240); do
  s=$(timeout 90 $J '[ -e ~/n2/done/prep ] && echo PREPDONE; ps -eo args | grep -c "^/home/jovyan/c2/venv/bin/python /home/jovyan/n2/bin/n2_prep.py"' 2>/dev/null | tr '\n' ' ')
  echo "$(ts) $s" >> launch.log
  case "$s" in *PREPDONE*) break ;; esac
  case "$s" in "0 "|"0") echo "$(ts) prep not running and not done" >> launch.log; $HT progress $TASK "$(ts) n2_prep stopped without its done marker; queue NOT launched. Worker to inspect ~/n2/logs/prep_manual.log." >> launch.log 2>&1; exit 1 ;; esac
  sleep 30
done
g=$(timeout 90 $J '/home/jovyan/c2/venv/bin/python -c "import json;g=json.load(open(\"/home/jovyan/n2/prep/guard.json\"));print(\"GUARD\", g[\"passes\"], g[\"n1_rule_raised\"], g[\"lean_guard_raised\"], g[\"n_containments\"], g[\"train_ids_in_test\"], g[\"train_statements_equal_to_test\"], g[\"n1_rule_injected\"], g[\"lean_guard_injected\"])"' 2>&1 | grep GUARD)
echo "$(ts) $g" >> launch.log
case "$g" in
  "GUARD True"*)
    timeout 90 $J 'cd ~/n2 && setsid nohup bash /home/jovyan/n2/bin/n2_queue.sh >> /home/jovyan/n2/logs/queue.driver.log 2>&1 < /dev/null & sleep 1; cd ~/n2 && setsid nohup bash /home/jovyan/n2/bin/n2_checkloop.sh >> /home/jovyan/n2/logs/checkloop.driver.log 2>&1 < /dev/null & sleep 2; ps -eo pid,args | grep "^ *[0-9]* bash /home/jovyan/n2/bin/n2_"' >> launch.log 2>&1
    echo "$(ts) launched" >> launch.log
    setsid nohup bash $here/n2_watch.sh > /dev/null 2>&1 < /dev/null &
    echo "$(ts) watcher started" >> launch.log ;;
  *) $HT progress $TASK "$(ts) L1 guard on the final training set did not pass ($g); queue NOT launched. Worker to inspect ~/n2/prep/guard.json." >> launch.log 2>&1 ;;
esac

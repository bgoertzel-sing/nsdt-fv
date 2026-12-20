#!/usr/bin/env bash
# C3 order, pod side: wait until the GPU queue has finished (~/c3/run/done/queue) and the check loop has exited after
# checking every unit, then run c3_final.sh (reports and everything the repository receives into ~/c3/commit).
set -u
C3=$HOME/c3
while true; do
  if [ -e $C3/run/done/queue ] && ! pgrep -f "^bash /home/jovyan/c3/bin/c3_checkloop.sh" >/dev/null; then break; fi
  sleep 120
done
echo "$(date -u +%FT%TZ) queue done and check loop finished; running c3_final.sh"
bash $C3/bin/c3_final.sh
echo "$(date -u +%FT%TZ) c3_final.sh exit $?"

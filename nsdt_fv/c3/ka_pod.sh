#!/usr/bin/env bash
# C3 keep-alive, pod side (added 2026-12-23 after the pod was lost while only pop-os kept it alive).
# Same method as the pop-os keep-alive (C0 method b): once a minute run ka_jupyter.py, which makes one authenticated
# GET api/contents on this pod's own Jupyter server (counted as activity, forwarded to the hub) and logs the server's
# and the hub's last_activity. ka_jupyter.py reads the token from the single-user server's environment; it is never
# printed or put on a command line. Runs inside the pod, so it does not depend on pop-os or on SSH.
# Start:  setsid nohup bash ~/c3/bin/ka_pod.sh >/dev/null 2>&1 < /dev/null &
# Stop:   touch ~/c3/ka_pod.stop        Log: ~/c3/logs/ka_pod.log (one line per minute)
set -u
STOP=${KA_STOP:-$HOME/c3/ka_pod.stop}
LOG=${KA_LOG:-$HOME/c3/logs/ka_pod.log}
KA=${KA_SCRIPT:-$HOME/c0/bin/ka_jupyter.py}
echo "$(date -u +%FT%TZ) ka_pod start pid $$" >> "$LOG"
while [ ! -e "$STOP" ]; do
  timeout 60 python3 -W ignore "$KA" >> "$LOG" 2>&1 || echo "$(date -u +%FT%TZ) ka_jupyter failed rc=$?" >> "$LOG"
  for i in 1 2 3 4 5 6; do [ -e "$STOP" ] && break; sleep 10; done
done
echo "$(date -u +%FT%TZ) ka_pod stopped" >> "$LOG"

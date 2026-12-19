#!/usr/bin/env bash
# C0 keep-alive (pop-os side), method (b) adopted at C0 step 1: once a minute, run ka_jupyter.py inside the pod,
# which makes one authenticated GET api/contents on the pod's own Jupyter server (counted as activity and forwarded
# to the hub) and logs the server's and the hub's last_activity. Method (a), a held SSH session running a command
# every minute, did not move the hub's last_activity (C0 step 1a).
# Stops when $KA_STOP exists. One log line per minute in $KA_LOG.
set -u
here=$(cd "$(dirname "$0")" && pwd)
KA_STOP=${KA_STOP:-./keepalive.stop}
KA_LOG=${KA_LOG:-./keepalive.log}
while [ ! -e "$KA_STOP" ]; do
  timeout 120 bash "$here/jhssh.sh" 'python3 -W ignore ~/c0/bin/ka_jupyter.py' >> "$KA_LOG" 2>&1 \
    || echo "$(date -u +%FT%TZ) ka_jupyter failed rc=$?" >> "$KA_LOG"
  for i in 1 2 3 4 5 6; do [ -e "$KA_STOP" ] && break; sleep 10; done
done
echo "$(date -u +%FT%TZ) keepalive stopped" >> "$KA_LOG"

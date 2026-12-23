#!/usr/bin/env bash
# C3 keep-alive, pop-os side, loud version (2026-12-23). Same per-minute method as c0/keepalive.sh (one authenticated
# Jupyter api/contents GET run inside the pod over SSH by ka_jupyter.py; SSH alone does not count), plus reporting:
# after KA_FAILS consecutive failed minutes it posts ONE hive progress report 'KEEP-ALIVE FAILING', then one
# 'KEEP-ALIVE RECOVERED' when a GET succeeds again; when it stops (stop file or signal) it posts 'KEEP-ALIVE STOPPED'.
# A failed post is retried (10 times, a minute apart). It cannot report pop-os itself being down or asleep: that is covered
# only by the in-pod keep-alive (c3/ka_pod.sh), which keeps the pod active without pop-os.
# Stop: touch $KA_STOP (default ./keepalive.stop). Log: $KA_LOG (default ./keepalive.log). Run from runs/C3/popos.
set -u
here=$(cd "$(dirname "$0")/../c0" && pwd)
KA_STOP=${KA_STOP:-./keepalive.stop}
KA_LOG=${KA_LOG:-./keepalive.log}
KA_FAILS=${KA_FAILS:-5}
TASK=${KA_TASK:-t-2026-12-20-nsdt-fv-c3}
HT=/opt/hive/agent-adapter/openclaw/hive-task
ts() { date -u +%FT%TZ; }
post1() { timeout 300 "$HT" progress "$TASK" "$1" >> "$KA_LOG" 2>&1; }
# post in the background (a slow hive must not delay the per-minute GET), retrying up to 10 times a minute apart
post() { ( for a in 1 2 3 4 5 6 7 8 9 10; do post1 "$1" && exit 0; sleep 60; done; echo "$(ts) hive post FAILED 10x" >> "$KA_LOG" ) & }
fails=0; alerted=0; pending=""
bye() {
  echo "$(ts) keepalive stopped ($1)" >> "$KA_LOG"
  post "$(ts) KEEP-ALIVE STOPPED on pop-os ($1). The pod stays active only through the in-pod keep-alive (~/c3/bin/ka_pod.sh) now; last pop-os line: $(grep -E 'contents |ka_jupyter failed' "$KA_LOG" | tail -1 | cut -c1-200)"
  wait; exit 0
}
trap 'bye signal' TERM INT HUP
echo "$(ts) keepalive (loud) start pid $$" >> "$KA_LOG"
while [ ! -e "$KA_STOP" ]; do
  out=$(timeout 120 bash "$here/jhssh.sh" 'python3 -W ignore ~/c0/bin/ka_jupyter.py' 2>&1); rc=$?
  echo "$out" >> "$KA_LOG"
  if [ $rc -eq 0 ] && echo "$out" | grep -q 'contents 200 '; then
    [ $alerted -eq 1 ] && pending="$(ts) KEEP-ALIVE RECOVERED: Jupyter GET from pop-os succeeds again after $fails failed minutes. $(echo "$out" | tail -1 | cut -c1-200)"
    fails=0; alerted=0
  else
    fails=$((fails+1)); echo "$(ts) ka_jupyter failed rc=$rc (fail $fails)" >> "$KA_LOG"
    if [ $fails -ge $KA_FAILS ] && [ $alerted -eq 0 ]; then
      alerted=1
      pending="$(ts) KEEP-ALIVE FAILING: the pop-os Jupyter GET has failed $fails minutes in a row (last: $(echo "$out" | tail -1 | tr -d '\r' | cut -c1-200)). The pod depends on the in-pod keep-alive until this recovers."
    fi
  fi
  if [ -n "$pending" ]; then post "$pending"; pending=""; fi
  for i in 1 2 3 4 5 6; do [ -e "$KA_STOP" ] && break; sleep 10; done
done
bye "stop file"

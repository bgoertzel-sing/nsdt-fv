#!/usr/bin/env bash
# ssh to the pod (alias jh) over one multiplexed connection: the gateway's TCP connect intermittently times out,
# so later commands reuse an open master connection. Retries a failed connect (exit 255) up to 3 times.
CP=${JH_CONTROL_PATH:-$HOME/.ssh/cm-jh-c0}
for a in 1 2 3; do
  ssh -o BatchMode=yes -o ConnectTimeout=30 -o ServerAliveInterval=30 -o ControlMaster=auto -o ControlPath="$CP" -o ControlPersist=900 jh "$@"
  rc=$?
  [ $rc -ne 255 ] && exit $rc
  sleep 5
done
exit $rc

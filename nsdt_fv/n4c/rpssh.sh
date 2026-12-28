#!/usr/bin/env bash
# ssh to the rented Runpod pod (N4C). Address and port are read from $N4C_LOCAL/rp.env (RP_HOST=..., RP_PORT=...,
# optional RP_USER, default root), which lives outside the repository (projects/nsdt-fv/artifacts/N4C by default) and is
# never committed. Key ~/.ssh/runpod_nsdt; host key pinned on first use in $N4C_LOCAL/known_hosts. One multiplexed
# connection; a failed connect (exit 255) is retried 3 times. Every call is appended to $N4C_LOCAL/rpssh.calls (time
# only, no command text) for the pod log.
L=${N4C_LOCAL:-/home/openclaw/research-agent/projects/nsdt-fv/artifacts/N4C}
[ -s "$L/rp.env" ] || { echo "no $L/rp.env" >&2; exit 255; }
. "$L/rp.env"
CP=$L/cm-rp
for a in 1 2 3; do
  date -u +%FT%TZ >> "$L/rpssh.calls"
  ssh -i ~/.ssh/runpod_nsdt -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=30 -o ServerAliveInterval=30 \
      -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$L/known_hosts" \
      -o ControlMaster=auto -o ControlPath="$CP" -o ControlPersist=900 -p "$RP_PORT" "${RP_USER:-root}@$RP_HOST" "$@"
  rc=$?
  [ $rc -ne 255 ] && exit $rc
  sleep 5
done
exit $rc

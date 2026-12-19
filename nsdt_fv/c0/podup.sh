#!/usr/bin/env bash
# C0 pod-up check (runs on pop-os). Confirms the JupyterHub pod answers over SSH and nvidia-smi runs.
# Exit 0: pod up.  Exit 2: pod gone and a plain 'ssh jh' is refused/times out -> block for andy (server start).
# Exit 3: ssh answers but nvidia-smi fails.  Exit 4: up, but the container restarted since the last check (every
# process lost): relaunch the queues, which resume from their done markers.  Every call appends one line to $PODUP_LOG.
# The gateway's TCP connect intermittently times out, so the check makes up to 3 attempts (jhssh.sh) before it
# falls back to the single plain 'ssh jh' check.
# Usage: podup.sh [label]        PODUP_LOG defaults to ./podup.log
set -u
here=$(cd "$(dirname "$0")" && pwd)
LOG=${PODUP_LOG:-./podup.log}
label=${1:-check}
ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
out=$(bash "$here/jhssh.sh" 'hostname; nvidia-smi --query-gpu=name --format=csv,noheader; df --output=pcent ~ | tail -1; echo "started=$(date -u -d "$(ps -o lstart= -p 1)" +%FT%TZ)"' 2>&1)
rc=$?
if [ $rc -eq 0 ]; then
  # A container restart (same pod name, every process gone) shows as a new start time of PID 1.
  st=$(echo "$out" | grep -o 'started=.*' | cut -d= -f2); prev=$(cat "$LOG.started" 2>/dev/null)
  echo "$st" > "$LOG.started"
  if [ -n "$prev" ] && [ "$prev" != "$st" ]; then
    echo "$(ts) $label RESTARTED container start $prev -> $st (processes lost; resume jobs from markers)" >> "$LOG"
    echo "$(ts) $label UP $(echo "$out" | tr '\n' ' ')" >> "$LOG"; exit 4
  fi
  echo "$(ts) $label UP $(echo "$out" | tr '\n' ' ')" >> "$LOG"; exit 0
fi
if [ $rc -eq 255 ]; then
  out2=$(ssh -o BatchMode=yes -o ConnectTimeout=20 jh 'hostname' 2>&1); rc2=$?
  if [ $rc2 -ne 0 ]; then
    echo "$(ts) $label DOWN ssh_rc=$rc2 $(echo "$out2" | tail -1)" >> "$LOG"; exit 2
  fi
  echo "$(ts) $label FLAKY first=255 plain_ssh=ok $(echo "$out2" | tail -1)" >> "$LOG"; exit 0
fi
echo "$(ts) $label SSH_OK_GPU_FAIL rc=$rc $(echo "$out" | tail -1)" >> "$LOG"; exit 3

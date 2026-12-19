#!/usr/bin/env bash
# C0: timed build of one repository with a wall-clock cap (lean-mlir's 30-minute test of plan 5.1). Same steps as
# build_repo.sh after its clone (the clone and overlay already exist from c0_build.sh): prefetch_revs.py, then
# 'lake exe cache get' (failure is a warning, as in build_repo.sh), then 'lake build', all inside 'timeout CAP'.
# Records one CSV row in $C0/build_times.csv and the last Lake progress line ([k/N]) in $C0/build_progress.<repo>.
# Usage: c0_build_capped.sh <repo> <cap seconds>
set -u
C0=${C0:-$HOME/c0}
repo=$1; cap=$2
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C0/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'   # see c0_build.sh
log=$C0/logs/build.$repo.capped.log
start=$(date -u +%FT%TZ); s0=$(date +%s)
timeout --signal=TERM --kill-after=30 "$cap" bash -c "cd '$C0/lean_repos/$repo' && python3 '$C0/bin/prefetch_revs.py' . \
  && { lake exe cache get || echo 'WARNING: lake exe cache get failed'; } && lake build" > "$log" 2>&1
rc=$?
echo "$repo,capped_${cap}s,$start,$(date -u +%FT%TZ),$(( $(date +%s) - s0 )),$rc" >> "$C0/build_times.csv"
grep -a -o '\[[0-9]*/[0-9]*\]' "$log" | tail -1 > "$C0/build_progress.$repo"
[ $rc -eq 0 ] && touch "$C0/done/build.$repo"
touch "$C0/done/capped.$repo"

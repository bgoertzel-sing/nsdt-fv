#!/usr/bin/env bash
# C0 build (runs on the pod, launched detached with setsid). Builds the shortlisted VeriSoftBench repositories at the
# benchmark's pinned commits with its own scripts/build_repo.sh (--clone: repos.json commit, build_config overlay,
# elan toolchain, 'lake exe cache get' for mathlib repos, 'lake build'). Everything lives under $C0 (in /home/jovyan).
# If build_repo.sh fails, or a clone exists without a done marker (resume after pod loss or abort), the repo is
# resumed in place: prefetch_revs.py (pinned dependency revs present; transient git errors retried), then
# 'lake exe cache get' (mathlib repos) and 'lake build' -- the same steps as build_repo.sh after its clone.
# Done marker: $C0/done/build.<repo>.  One CSV row per attempt in $C0/build_times.csv.
# Usage: c0_build.sh repo1 repo2 ...
set -u
C0=${C0:-$HOME/c0}
VSB=$C0/vsb
OUT=$C0/lean_repos
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C0/tmp
# The pod's HTTP(S) proxy (127.0.0.1:13128) failed about half of the requests at C0 (CONNECT 502 / no answer: git exit
# 128, mathlib cache downloads), while direct egress answered every time, so jobs here go direct.
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'
mkdir -p "$OUT" "$C0/done" "$C0/logs" "$TMPDIR"
CSV=$C0/build_times.csv
[ -f "$CSV" ] || echo "repo,attempt_kind,start_utc,end_utc,seconds,exit" > "$CSV"
resume() {   # $1 repo
  ( cd "$OUT/$1" && python3 "$C0/bin/prefetch_revs.py" . \
    && { if grep -q '"mathlib"' lake-manifest.json; then lake exe cache get; else true; fi; } && lake build )
}
for repo in "$@"; do
  marker=$C0/done/build.$repo
  if [ -e "$marker" ]; then echo "skip $repo (done)"; continue; fi
  log=$C0/logs/build.$repo.log
  if [ -f "$OUT/$repo/lean-toolchain" ] && [ -e "$C0/done/clone.$repo" ]; then
    start=$(date -u +%FT%TZ); s0=$(date +%s)
    echo "=== resume $start" >> "$log"; resume "$repo" >> "$log" 2>&1; rc=$?
    echo "$repo,resume,$start,$(date -u +%FT%TZ),$(( $(date +%s) - s0 )),$rc" >> "$CSV"
  else
    start=$(date -u +%FT%TZ); s0=$(date +%s)
    ( cd "$VSB" && bash scripts/build_repo.sh "$repo" --clone build_config "$OUT" ) >> "$log" 2>&1; rc=$?
    [ -f "$OUT/$repo/lean-toolchain" ] && [ ! -d "$OUT/$repo/.git" ] && touch "$C0/done/clone.$repo"
    echo "$repo,full,$start,$(date -u +%FT%TZ),$(( $(date +%s) - s0 )),$rc" >> "$CSV"
    if [ $rc -ne 0 ] && [ -e "$C0/done/clone.$repo" ]; then
      start=$(date -u +%FT%TZ); s0=$(date +%s)
      echo "=== resume after failure $start" >> "$log"; resume "$repo" >> "$log" 2>&1; rc=$?
      echo "$repo,resume_after_failure,$start,$(date -u +%FT%TZ),$(( $(date +%s) - s0 )),$rc" >> "$CSV"
    fi
  fi
  [ $rc -eq 0 ] && touch "$marker"
done

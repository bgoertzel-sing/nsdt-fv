#!/usr/bin/env bash
# N2 lean-mlir prep: copy of nsdt_fv/c1/c1_build.sh with one change (marked LM): 'lake exe cache get' is skipped for
# the snapshots listed in LM_NO_CACHE (space-separated), whose Mathlib rev has no files in Mathlib's cache: lean-mlir@w1
# (mathlib b36f8b22, nightly-testing-2025-01-26: 0 of the first 379 files found, a sampled file 404 on both cache hosts,
# 2026-12-23) and lean-mlir@w2 (mathlib 3fdd607, nightly-2025-12-01: 0 of 7675 files at C0, ~/c0/logs/build.lean-mlir.log).
# The tool walks every file (about an hour of wall time) and downloads nothing, so skipping it leaves the build unchanged.
# For w2, VeriSoftBench's build_repo.sh runs its own cache get (its failure is a warning there); unchanged.
# Original header:
# C1 snapshot builds (pod side, launched detached with setsid). One snapshot = one repository built at a window's last
# commit (plan 5.2). Window 2 ends at the benchmark's pinned commit c*: it is built with VeriSoftBench's own
# scripts/build_repo.sh --clone (repos.json commit + the benchmark's build_config overlay), i.e. the benchmark's
# environment, as at C0 (without C0's post-build patches). Window 1 ends at an earlier commit: a git worktree of a full
# clone at that commit, with the repository's own lean-toolchain and lake-manifest (no overlay), then
# prefetch_revs.py (pinned dependency revs present), 'lake exe cache get' for mathlib repositories, and 'lake build'.
# A failed 'lake build' still yields a usable snapshot for the modules that built (counted in snap_modules.csv).
# Done marker $C1/done/build.<snap> after a complete attempt (any lake exit code); one CSV row per attempt in
# $C1/build_times.csv. Usage: c1_build.sh <snap>...   with <snap> = <repo>@w<j>; commits from $C1/snapshots.tsv.
set -u
C1=${C1:-$HOME/c1}
C0=${C0:-$HOME/c0}
VSB=$C0/vsb
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C1/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'   # as at C0 (c0_build.sh)
mkdir -p "$C1/snap" "$C1/done" "$C1/logs" "$TMPDIR" "$C1/git"
CSV=$C1/build_times.csv
[ -f "$CSV" ] || echo "snapshot,attempt_kind,start_utc,end_utc,seconds,exit" > "$CSV"
row() { echo "$1,$2,$3,$(date -u +%FT%TZ),$(( $(date +%s) - $4 )),$5" >> "$CSV"; }
deps_and_build() {   # in the snapshot dir
  python3 "$C0/bin/prefetch_revs.py" . \
    && { if grep -q '"mathlib"' lake-manifest.json && [[ " ${LM_NO_CACHE:-} " != *" $snap "* ]]; then lake exe cache get; else true; fi; } && lake build   # LM
}
for snap in "$@"; do
  marker=$C1/done/build.$snap
  [ -e "$marker" ] && { echo "skip $snap"; continue; }
  repo=${snap%@*}; w=${snap#*@}
  commit=$(awk -v s="$snap" '$1==s {print $3}' "$C1/snapshots.tsv")
  [ -n "$commit" ] || { echo "no commit for $snap"; continue; }
  d=$C1/snap/$snap; log=$C1/logs/build.$snap.log
  start=$(date -u +%FT%TZ); s0=$(date +%s)
  if [ "$w" = "w2" ]; then
    if [ ! -f "$d/lean-toolchain" ]; then
      tmp=$C1/snap/.w2tmp.$repo; rm -rf "$tmp"; mkdir -p "$tmp"
      ( cd "$VSB" && bash scripts/build_repo.sh "$repo" --clone build_config "$tmp" ) >> "$log" 2>&1; rc=$?
      mv "$tmp/$repo" "$d" && rmdir "$tmp"; kind=full
    else
      kind=resume
      if [ -f "$C1/bin/patch.$snap.sh" ]; then   # a documented build fix for this snapshot (see the script)
        echo "=== patch $C1/bin/patch.$snap.sh" >> "$log"; ( cd "$d" && bash "$C1/bin/patch.$snap.sh" ) >> "$log" 2>&1
      fi
      ( cd "$d" && elan toolchain install "$(tr -d '[:space:]' < lean-toolchain)" && deps_and_build ) >> "$log" 2>&1; rc=$?
    fi
    if [ $rc -ne 0 ] && [ "$kind" = full ] && [ -f "$d/lean-toolchain" ]; then
      row "$snap" full "$start" "$s0" "$rc"; start=$(date -u +%FT%TZ); s0=$(date +%s); kind=resume_after_failure
      echo "=== resume after failure $start" >> "$log"; ( cd "$d" && deps_and_build ) >> "$log" 2>&1; rc=$?
    fi
  else
    if [ ! -f "$d/lean-toolchain" ]; then
      git -C "$C1/git/$repo" worktree prune; git -C "$C1/git/$repo" worktree add -q -f --detach "$d" "$commit" >> "$log" 2>&1
      kind=full
    else
      kind=resume
    fi
    if [ -f "$C1/bin/patch.$snap.sh" ]; then   # a documented build fix for this snapshot (see the script)
      echo "=== patch $C1/bin/patch.$snap.sh" >> "$log"; ( cd "$d" && bash "$C1/bin/patch.$snap.sh" ) >> "$log" 2>&1
    fi
    ( cd "$d" && elan toolchain install "$(tr -d '[:space:]' < lean-toolchain)" && deps_and_build ) >> "$log" 2>&1; rc=$?
    if [ $rc -ne 0 ]; then   # one retry of the dependency steps (transient git/cache errors seen at C0)
      row "$snap" "$kind" "$start" "$s0" "$rc"; start=$(date -u +%FT%TZ); s0=$(date +%s); kind=retry
      echo "=== retry $start" >> "$log"; ( cd "$d" && deps_and_build ) >> "$log" 2>&1; rc=$?
    fi
  fi
  row "$snap" "$kind" "$start" "$s0" "$rc"
  touch "$marker"
done
echo "c1_build finished $(date -u +%FT%TZ)"

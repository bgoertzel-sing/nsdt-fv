#!/bin/bash
# N4A step 1: bare, blob-size-limited clones of the candidate repositories (n4a/candidates.tsv) into a scratch
# directory OUTSIDE this repository (as C1prep's runs/C1prep/clone.sh). github.com only; nothing is built or run.
#   nsdt_fv/n4a/clone.sh /path/to/scratch [name ...]
set -uo pipefail
SCRATCH=${1:?scratch dir}; shift
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$SCRATCH/clones"
grep -v '^#' "$HERE/candidates.tsv" | while IFS=$'\t' read -r name url area; do
  [ -z "$name" ] && continue
  if [ $# -gt 0 ]; then case " $* " in *" $name "*) ;; *) continue ;; esac; fi
  [ -d "$SCRATCH/clones/$name.git" ] && { echo "have $name"; continue; }
  s0=$(date +%s)
  if git clone --bare --filter=blob:limit=2m --quiet "$url" "$SCRATCH/clones/$name.git.tmp"; then
    mv "$SCRATCH/clones/$name.git.tmp" "$SCRATCH/clones/$name.git"; echo "cloned $name $(( $(date +%s) - s0 ))s"
  else rm -rf "$SCRATCH/clones/$name.git.tmp"; echo "FAILED $name"; fi
done
echo "clone.sh finished $(date -u +%FT%TZ)"

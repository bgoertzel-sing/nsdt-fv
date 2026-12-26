#!/usr/bin/env bash
# N4B CPU preparation on the pod (order t-2026-12-26-nsdt-fv-n4b-pilot), each step skipped when its done marker exists:
#   1. build: the pilot snapshots (N4A's worktrees at the window end commits) get their packages again (N4A's queue removed
#      .lake/packages to save disk): prefetch_revs.py, 'lake exe cache get' when Mathlib is a dependency, 'lake build';
#      seconds in ~/n4b/build_times.csv
#   2. extract (n4b_extract.py)        3. REPLs (n4b_repl_setup.sh)        4. prep (n4b_prep.py; embeddings on the GPU, ~1 min)
#   5. checks through N2's checker (n2_check.py, C1=~/n4b): baseline jobs (trivial items, canaries), then the ground-truth
#      canary (every item's ground truth, negatives); rows in ~/n4b/check/{base,gt}
# Log ~/n4b/logs/pipeline.log. Start: setsid nohup bash ~/n4b/bin/n4b_pipeline.sh >> ~/n4b/logs/pipeline.log 2>&1 < /dev/null &
set -u
H=$HOME; N=$H/n4b; B=$N/bin; PY=$H/c2/venv/bin/python
export PATH=$H/.elan/bin:$PATH TMPDIR=$N/tmp HF_HOME=$H/c2/hf HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 C1=$N C0=$H/c0
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
mkdir -p $N/done $N/logs $N/tmp $N/check
log() { echo "$(date -u +%FT%TZ) $*"; }
CSV=$N/build_times.csv; [ -f $CSV ] || echo "snapshot,step,start_utc,seconds,exit" > $CSV
for s in lean4lean@n4b FLT@n4b; do
  [ -e $N/done/build.$s ] && continue
  d=$N/snap/$s; L=$N/logs/build.$s.log
  ( cd $d || exit 1
    t0=$(date +%s); st=$(date -u +%FT%TZ)
    python3 $H/c0/bin/prefetch_revs.py . >> $L 2>&1; echo "$s,deps,$st,$(( $(date +%s) - t0 )),$?" >> $CSV
    if grep -q '"mathlib"' lake-manifest.json 2>/dev/null; then
      t1=$(date +%s); st=$(date -u +%FT%TZ); timeout 3600 lake exe cache get >> $L 2>&1; rc=$?
      echo "$s,cache,$st,$(( $(date +%s) - t1 )),$rc" >> $CSV
    fi
    t2=$(date +%s); st=$(date -u +%FT%TZ); timeout 7200 lake build >> $L 2>&1; rc=$?
    echo "$s,build,$st,$(( $(date +%s) - t2 )),$rc" >> $CSV
    exit $rc ) && touch $N/done/build.$s && log "build $s ok" || { log "build $s FAILED (see $L)"; exit 1; }
done
if [ ! -e $N/done/extract ]; then
  log "extract start"; ( cd $N && $PY $B/n4b_extract.py > $N/logs/extract.out 2>&1 ); log "extract end rc=$?"
  [ -e $N/done/extract ] || { log "extract FAILED"; exit 1; }
fi
for tc in v4.36.0 v4.37.0-rc1; do
  [ -e $N/done/repl.$tc ] || bash $B/n4b_repl_setup.sh leanprover/lean4:$tc >> $N/logs/repl_setup.out 2>&1
  [ -e $N/done/repl.$tc ] || { log "repl $tc FAILED"; exit 1; }
done
if [ ! -e $N/done/prep ]; then
  log "prep start"; $PY $B/n4b_prep.py > $N/logs/prep.out 2>&1; log "prep end rc=$?"
  [ -e $N/done/prep ] || { log "prep FAILED"; exit 1; }
fi
cd $N
for c in base gt; do
  [ -e $N/done/check.$c ] && continue
  log "check $c start"
  python3 $B/n2_check.py --jobs $N/prep/${c}_jobs.jsonl --out $N/check/$c --workers ${N4B_CHECK_WORKERS:-8} >> $N/logs/check.$c.log 2>&1
  [ -e $N/check/$c/complete ] && touch $N/done/check.$c && log "check $c done" || { log "check $c INCOMPLETE"; exit 1; }
done
touch $N/done/pipeline; log "pipeline done"


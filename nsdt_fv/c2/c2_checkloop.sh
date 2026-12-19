#!/usr/bin/env bash
# C2 check loop on the pod (CPU, beside the GPU queue): the known-answer canary first, then every generation unit's
# distinct candidates with the fast checker (c2_check.py, P=8), rebuilt as chunks arrive; a unit's checks are done when
# its generation was done before the jobs were built and the checker reports the run complete.
# Stops when ~/c2/checkloop.stop exists, or when the queue is done and every unit's checks are done.
set -u
# C2 may name another root (the re-scoped ~/c2s); scripts and venv stay in ~/c2.
C2=${C2:-$HOME/c2}; B=$HOME/c2/bin; PY=$HOME/c2/venv/bin/python
export C1=$HOME/c1 C0=$HOME/c0 C2
cd $C2; mkdir -p check done logs gens
log() { echo "$(date -u +%FT%TZ) $*"; }
P=${C2_CHECK_WORKERS:-8}
while [ ! -e $C2/checkloop.stop ]; do
  if [ -e done/prep ] && [ ! -e done/check.gt ]; then
    rm -f check/gt/complete
    python3 $B/c2_check.py --jobs prep/gt_jobs.jsonl --out check/gt --workers $P >> logs/check.gt.log 2>&1
    [ -e check/gt/complete ] && touch done/check.gt && log "canary checks done"
  fi
  busy=0
  for d in gens/*/; do
    [ -d "$d" ] || continue
    u=$(basename $d)
    [ -e done/check.$u ] && continue
    g=0; [ -e done/gen.$u ] && g=1
    n=$($PY $B/c2_units.py jobs $u)
    rm -f check/$u/complete
    python3 $B/c2_check.py --jobs check/$u/jobs.jsonl --out check/$u --workers $P >> logs/check.$u.log 2>&1
    if [ $g -eq 1 ] && [ -e check/$u/complete ]; then touch done/check.$u; log "checks of $u done ($n jobs)"; fi
    busy=1
  done
  if [ -e done/queue ] && [ $(ls gens | wc -l) -le $(ls done | grep -c '^check\..*__B') ]; then log "all checks done"; break; fi
  [ $busy -eq 0 ] && sleep 60 || sleep 20
done

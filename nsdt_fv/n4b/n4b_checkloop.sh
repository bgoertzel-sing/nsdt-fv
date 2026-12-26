#!/usr/bin/env bash
# N4B check loop on the pod (CPU, beside the GPU queue): N3's n3_checkloop.sh for the root ~/n4b/run, with N2's checker
# (n2_check.py, C1=~/n4b: the pilot snapshots and their REPLs) and N3's n3_units.py (N3=~/n4b: job fields from
# ~/n4b/prep/items.json). The known-answer canary ran before (n4b_pipeline.sh, ~/n4b/check/gt). Every unit's distinct
# candidates are checked as chunks arrive (resumable by job id); a unit is done when its generation was done before its
# jobs were built and the checker reports the run complete. Stops at ~/n4b/checkloop.stop, or when ~/n4b/run/done/queue
# exists and every unit is checked.
set -u
H=$HOME; N=$H/n4b; B=$N/bin; PY=$H/c2/venv/bin/python; R=$N/run
export C1=$N C0=$H/c0 N3=$N
P=${N4B_CHECK_WORKERS:-8}
log() { echo "$(date -u +%FT%TZ) $*"; }
mkdir -p $R/check $R/done $R/logs $R/gens
cd $R
while [ ! -e $N/checkloop.stop ]; do
  busy=0
  for d in gens/*/; do
    [ -d "$d" ] || continue
    u=$(basename $d)
    [ -e done/check.$u ] && continue
    g=0; [ -e done/gen.$u ] && g=1
    n=$($PY $B/n3_units.py jobs $u)
    rm -f check/$u/complete
    python3 $B/n2_check.py --jobs check/$u/jobs.jsonl --out check/$u --workers $P >> logs/check.$u.log 2>&1
    if [ $g -eq 1 ] && [ -e check/$u/complete ]; then touch done/check.$u; log "checks of $u done ($n jobs)"; fi
    busy=1
  done
  if [ -e done/queue ]; then
    left=0; for d in gens/*/; do [ -e done/check.$(basename $d) ] || left=1; done
    [ $left -eq 0 ] && { log "all checks done"; touch $N/done/checks; break; }
  fi
  [ $busy -eq 0 ] && sleep 60 || sleep 20
done


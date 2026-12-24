#!/usr/bin/env bash
# N3 check loop on the pod (CPU, beside the GPU queue): N2's n2_checkloop.sh for the root ~/n3/run, with N2's checker
# (n2_check.py, copied unchanged to ~/n3/bin) and n3_units.py. First the known-answer canary (N2's gt_jobs.jsonl)
# through the same checker; then every unit's distinct candidates, job lists rebuilt as chunks arrive (resumable by
# job id). A unit's checks are done when its generation was done before its jobs were built and the checker reports
# the run complete. Stops at ~/n3/checkloop.stop, or when ~/n3/run/done/queue exists and every unit is checked.
set -u
H=$HOME; N3=$H/n3; B=$N3/bin; PY=$H/c2/venv/bin/python; R=$N3/run
export C1=$H/c1 C0=$H/c0
P=${N3_CHECK_WORKERS:-8}
log() { echo "$(date -u +%FT%TZ) $*"; }
mkdir -p $R/check $R/done $R/logs $R/gens
cd $R
while [ ! -e $N3/checkloop.stop ]; do
  busy=0
  if [ -e $N3/done/prep ] && [ ! -e done/check.gt ]; then
    python3 $B/n2_check.py --jobs $N3/prep/gt_jobs.jsonl --out check/gt --workers $P >> logs/check.gt.log 2>&1
    [ -e check/gt/complete ] && touch done/check.gt && log "canary checks done"
    busy=1
  fi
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
    [ -e done/check.gt ] || left=1
    [ $left -eq 0 ] && { log "all checks done"; touch $N3/done/checks; break; }
  fi
  [ $busy -eq 0 ] && sleep 60 || sleep 20
done

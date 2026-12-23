#!/usr/bin/env bash
# C3 check loop on the pod (CPU, beside the GPU queue), over both roots of the C3 order: ~/c3/g1 (C2b) and ~/c3/run
# (C3). As C2's c2_checkloop.sh: every unit's distinct candidates go through C1's fast checker (c2_check.py, P=8, memory
# guard on), job lists rebuilt as chunks arrive (c2_units.py jobs, resumable by job id); a unit's checks are done when
# its generation was done before the jobs were built and the checker reports the run complete. ~/c3/run first runs
# the known-answer canary restricted to the evaluation subset (prep/gt_jobs.jsonl). Stops at ~/c3/checkloop.stop, or
# when ~/c3/run/done/queue exists and every unit of both roots is checked.
set -u
H=$HOME; B=$H/c3/bin; PY=$H/c2/venv/bin/python
export C1=$H/c1 C0=$H/c0
P=${C3_CHECK_WORKERS:-8}
log() { echo "$(date -u +%FT%TZ) $*"; }
while [ ! -e $H/c3/checkloop.stop ]; do
  busy=0
  for root in $H/c3/g1 $H/c3/run; do
    [ -d $root/gens ] || continue
    cd $root; mkdir -p check done logs
    if [ "$root" = "$H/c3/run" ] && [ -e prep/gt_jobs.jsonl ] && [ ! -e done/check.gt ]; then
      python3 $B/c2_check.py --jobs prep/gt_jobs.jsonl --out check/gt --workers $P >> logs/check.gt.log 2>&1
      [ -e check/gt/complete ] && touch done/check.gt && log "canary checks done ($root)"
    fi
    for d in gens/*/; do
      [ -d "$d" ] || continue
      u=$(basename $d)
      [ -e done/check.$u ] && continue
      g=0; [ -e done/gen.$u ] && g=1
      n=$(C2=$root $PY $B/c2_units.py jobs $u)
      rm -f check/$u/complete
      python3 $B/c2_check.py --jobs check/$u/jobs.jsonl --out check/$u --workers $P >> logs/check.$u.log 2>&1
      if [ $g -eq 1 ] && [ -e check/$u/complete ]; then touch done/check.$u; log "checks of $u done ($n jobs, $root)"; fi
      busy=1
    done
  done
  if [ -e $H/c3/run/done/queue ]; then
    left=0
    for root in $H/c3/g1 $H/c3/run; do for d in $root/gens/*/; do [ -e $root/done/check.$(basename $d) ] || left=1; done; done
    [ $left -eq 0 ] && { log "all checks done"; break; }
  fi
  [ $busy -eq 0 ] && sleep 60 || sleep 20
done

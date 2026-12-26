#!/usr/bin/env bash
# N4C check loop on Ilya's pod: N4B's n4b_checkloop.sh for the root ~/n4c/run with N4B's checker and bookkeeping
# unchanged (~/n4b/bin/n2_check.py with C1=~/n4b: the pilot snapshots and their REPLs; ~/n4b/bin/n3_units.py with
# N3=~/n4c, whose prep/ is a link to ~/n4b/prep). Rows arrive from the rented pod through n4c_sync.sh, which marks
# run/done/gen.<unit> only after the copy is checked. Stops at ~/n4c/checkloop.stop, or when run/done/queue exists and
# every unit is checked. Set N4C_ROOT for the dry-run check (~/n4c/drychk).
set -u
H=$HOME; N=${N4C_ROOT:-$H/n4c}; B=$H/n4b/bin; PY=$H/c2/venv/bin/python; R=$N/run
export C1=$H/n4b C0=$H/c0 N3=$N
P=${N4C_CHECK_WORKERS:-8}
log() { echo "$(date -u +%FT%TZ) $*"; }
mkdir -p $R/check $R/done $R/logs $R/gens
cd $R
while [ ! -e $N/checkloop.stop ]; do
  busy=0
  for d in gens/*/; do
    [ -d "$d" ] || continue
    u=$(basename $d)
    [ -e done/check.$u ] && continue
    [ -e done/gen.$u ] || continue
    n=$($PY $B/n3_units.py jobs $u)
    rm -f check/$u/complete
    python3 $B/n2_check.py --jobs check/$u/jobs.jsonl --out check/$u --workers $P >> logs/check.$u.log 2>&1
    if [ -e check/$u/complete ]; then touch done/check.$u; log "checks of $u done ($n jobs)"; fi
    busy=1
  done
  if [ -e done/queue ]; then
    left=0; for d in gens/*/; do [ -e done/check.$(basename $d) ] || left=1; done
    [ $left -eq 0 ] && { log "all checks done"; touch $N/done/checks; break; }
  fi
  [ $busy -eq 0 ] && sleep 60 || sleep 20
done

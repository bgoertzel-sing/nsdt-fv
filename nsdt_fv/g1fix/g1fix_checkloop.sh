#!/usr/bin/env bash
# Order t-2026-12-26-nsdt-fv-g1-seed-fix: checks of the regenerated B6 units with N2's checker and job builder
# (n2_check.py, n2_units.py from ~/n2/bin, unchanged), at most 4 workers (pod rule: a repo scan shares the CPUs).
# n2_units.py reads N2=<root>: <root>/prep -> ~/n2/prep (N2's items, read only), <root>/g1 -> ~/g1fix.
# First the known-answer canary (N2's gt_jobs) through the same checker, then each unit once its generation is done.
set -u
H=$HOME; G=$H/g1fix; PY=$H/c2/venv/bin/python; B=$H/n2/bin; R=$G/n2root
export C1=$H/c1 C0=$H/c0 N2=$R
mkdir -p $R $G/check $G/done $G/logs
[ -e $R/prep ] || ln -s $H/n2/prep $R/prep
[ -e $R/g1 ] || ln -s $G $R/g1
W=4
log() { echo "$(date -u +%FT%TZ) $*"; }
cd $G
while [ ! -e $G/checkloop.stop ]; do
  busy=0
  if [ ! -e done/check.gt ]; then
    python3 $B/n2_check.py --jobs $H/n2/prep/gt_jobs.jsonl --out check/gt --workers $W >> logs/check.gt.log 2>&1
    [ -e check/gt/complete ] && touch done/check.gt && log "canary checks done"
    busy=1
  fi
  for u in qwen3-1.7b__B6__curated qwen3-1.7b__B6__retrieved; do
    [ -d gens/$u ] || continue
    [ -e done/check.$u ] && continue
    g=0; [ -e done/gen.$u ] && g=1
    n=$($PY $B/n2_units.py jobs $u)
    rm -f check/$u/complete
    python3 $B/n2_check.py --jobs check/$u/jobs.jsonl --out check/$u --workers $W >> logs/check.$u.log 2>&1
    if [ $g -eq 1 ] && [ -e check/$u/complete ]; then touch done/check.$u; log "checks of $u done ($n jobs)"; fi
    busy=1
  done
  left=0; for u in qwen3-1.7b__B6__curated qwen3-1.7b__B6__retrieved gt; do [ -e done/check.$u ] || left=1; done
  [ $left -eq 0 ] && { $PY $B/n2_units.py outcomes $G/commit > logs/outcomes.log 2>&1; log "all checks done; outcomes exported"; touch done/checks; break; }
  [ $busy -eq 0 ] && sleep 60 || sleep 20
done

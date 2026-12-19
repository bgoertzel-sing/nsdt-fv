#!/usr/bin/env bash
# C0 rev 2 (review 1 of t-2026-12-18-nsdt-fv-c0): the measurement and T6 rerun with the corrected prefix/tail split
# (c0_split.py). Run suffix S: '_r2' was the first rev-2 pass (superseded: its split took a nested block comment's inner
# '/-' as the comment start, so task 271's prefix failed; t6b_r2 was stopped); '_r2b' is the pass with nested
# comments handled, the one reported.
# Pilot (the 11 tasks whose rev-1 prefix failed, task 271, plus controls; gt and sorry), then the full run at the
# rev-1 choice P=8 (not resumed), then T6 on the same seed-0 sample of 200 (two runs, fresh REPLs each), then
# c0_collect.py. Each run is skipped when its done marker exists. The P sweep is not rerun.
set -u
C0=${C0:-$HOME/c0}
B=$C0/bin
S=${S:-_r2b}
REPOS=${REPOS:-clean,iris-lean,lean-formal-reasoning-program,capless-lean}
P=${FINAL_P:-8}
run() { [ -e "$C0/done/fast.$1" ] || python3 -W ignore "$B/c0_fast.py" --run-id "$@" > "$C0/logs/fast.$1.log" 2>&1; }
run "pilot$S" --workers 4 --repos "$REPOS" --tasks 138,144,91,92,93,94,96,97,98,99,101,271,132,123,128,130 --kinds gt,sorry
run "final${P}$S" --workers "$P" --repos "$REPOS"
run "t6a$S" --workers "$P" --repos "$REPOS" --sample 200 --seed 0
run "t6b$S" --workers "$P" --repos "$REPOS" --sample 200 --seed 0
python3 "$B/c0_collect.py" > "$C0/logs/collect$S.log" 2>&1
touch "$C0/done/queue$S"

#!/usr/bin/env bash
# N4C layout on Ilya's pod for the checks (run once; idempotent). ~/n4c (or $1) gets links to N4B's frozen inputs, so
# N4B's checker and bookkeeping run unchanged on the 8B rows: prep, stream, sets.json, sets_public.json, canary.json,
# build_times.csv, bin/n3_units.py -> ~/n4b/...; run/ is N4C's own.
set -eu
N=${1:-$HOME/n4c}
mkdir -p $N/run/done $N/run/gens $N/logs $N/done $N/incoming
for f in prep stream sets.json sets_public.json canary.json build_times.csv; do [ -e $N/$f ] || ln -s $HOME/n4b/$f $N/$f; done
mkdir -p $N/bin; [ -e $N/bin/n3_units.py ] || ln -s $HOME/n4b/bin/n3_units.py $N/bin/n3_units.py
ls -la $N

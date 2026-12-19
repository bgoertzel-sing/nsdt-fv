#!/usr/bin/env bash
# C1: redo clean@w2 with its build fix (patch.clean@w2.sh): the first build/extraction of this snapshot ran without it,
# so 72 of 128 modules failed to build (everything importing Clean.Circuit) and the extraction saw only 56 modules.
# The superseded extraction is kept in $C1/superseded/. Waits until the running checkers are done (the build is
# CPU-heavy and bv_decide calls in Clean.Utils.Rotation time out under load).
set -u
C1=${C1:-$HOME/c1}
while pgrep -f "^python3 /home/jovyan/c1/bin/c1_check.py" >/dev/null; do sleep 20; done
mkdir -p "$C1/superseded"
rm -f "$C1/done/build.clean@w2" "$C1/done/extract.clean@w2"
bash "$C1/bin/c1_build.sh" clean@w2
[ -d "$C1/out/clean@w2" ] && mv "$C1/out/clean@w2" "$C1/superseded/out.clean@w2.unpatched"
python3 "$C1/bin/c1_extract.py" clean@w2 >> "$C1/logs/extract.clean@w2.redo.log" 2>&1
echo "$(date -u +%FT%TZ) redo clean@w2 done (extract marker: $([ -e "$C1/done/extract.clean@w2" ] && echo yes || echo no))"

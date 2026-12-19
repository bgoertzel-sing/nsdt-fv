#!/usr/bin/env bash
# C0 job queue (pod side, launched with launch.sh): runs the remaining build-phase steps in order, each skipped when
# its done marker exists, so the queue can be relaunched after a pod loss and resumes from the first unfinished step.
#   1. wait for c0_build.sh to end   2. benchmark patches for clean, iris-lean, lean-formal-reasoning-program
#   3. lean-mlir: the rest of its 30-minute build budget (LEANMLIR_CAP seconds)   4. lean-mlir patches if it built
#   5. T5 on every built repository (T5_WORKERS reference checkers)
set -u
C0=${C0:-$HOME/c0}
B=$C0/bin
LEANMLIR_CAP=${LEANMLIR_CAP:-1180}
T5_WORKERS=${T5_WORKERS:-8}
while pgrep -f "^bash /home/jovyan/c0/bin/c0_build.sh" > /dev/null; do sleep 20; done
echo "$(date -u +%FT%TZ) builds ended"
for r in clean iris-lean lean-formal-reasoning-program; do
  [ -e "$C0/done/patch.$r" ] || bash "$B/c0_patches.sh" "$r" > "$C0/logs/patch.$r.log" 2>&1
  echo "$(date -u +%FT%TZ) patch $r rc=$?"
done
[ -e "$C0/done/capped.lean-mlir" ] || bash "$B/c0_build_capped.sh" lean-mlir "$LEANMLIR_CAP"
echo "$(date -u +%FT%TZ) lean-mlir capped build: $(tail -1 $C0/build_times.csv) progress $(cat $C0/build_progress.lean-mlir 2>/dev/null)"
if [ -e "$C0/done/build.lean-mlir" ] && [ ! -e "$C0/done/patch.lean-mlir" ]; then
  bash "$B/c0_patches.sh" lean-mlir > "$C0/logs/patch.lean-mlir.log" 2>&1
fi
repos=""
for r in clean iris-lean lean-formal-reasoning-program capless-lean lean-mlir; do
  [ -e "$C0/lean_repos/$r/lean-toolchain" ] && { [ -e "$C0/done/build.$r" ] || [ -e "$C0/done/patch.$r" ]; } && repos="$repos $r"
done
echo "$(date -u +%FT%TZ) T5 on:$repos"
python3 -W ignore "$B/c0_t5.py" "$T5_WORKERS" $repos > "$C0/logs/t5.log" 2>&1
echo "$(date -u +%FT%TZ) T5 exit $?"
touch "$C0/done/queue1"

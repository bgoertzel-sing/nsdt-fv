#!/usr/bin/env bash
# N2 lean-mlir prep queue, phase 1 (new, not a copy): clone, build the window snapshots, ntp-toolkit, pilots,
# extraction, with C1's scripts copied into ~/n2/lm/bin and run with C1=~/n2/lm, C0=~/c0: the build through
# lm_build.sh (= c1_build.sh, the empty Mathlib cache step skipped for LM_NO_CACHE), the toolkit through c1_toolkit.sh
# (unchanged), the extraction through lm_extract.py (= c1_extract.py, retry of unbuilt modules only). Before an
# extraction: lm_pilot.py (seeded sample of C1's build_all step) and lm_xpilot.py (seeded sample of the extraction),
# with CPU projections; with run/STOP_AFTER_PILOT present the queue stops after the pilots (the projections decide
# whether the extraction fits the 8 CPU-hour budget). Each step through lm_step.py (nice -n 19, taskset 4 CPUs, CPU
# and wall in cpu_steps.csv). Resumable: done markers in ~/n2/lm/done. lm_guard.py pauses the tree on memory and stops
# it at the 8 CPU-hour build budget.
# Launch: setsid nohup bash ~/n2/lm/bin/lm_queue.sh >> ~/n2/lm/logs/queue.log 2>&1 < /dev/null &
set -u
export C1=$HOME/n2/lm C0=$HOME/c0 LEAN_NUM_THREADS=4 LM_CPUS=${LM_CPUS:-20-23} LM_NO_CACHE=${LM_NO_CACHE:-lean-mlir@w1}
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C1/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'
cd "$C1" || exit 1
mkdir -p run done logs tmp git out
echo $$ > run/driver.pid
echo build > run/phase
S="python3 $C1/bin/lm_step.py"
SNAPS=${LM_SNAPS:-lean-mlir@w1 lean-mlir@w2}
log() { echo "$(date -u +%FT%TZ) $*"; }
log "queue start pid $$ snaps $SNAPS"
if [ ! -d git/lean-mlir/.git ]; then
  $S clone build -- git clone -q https://github.com/opencompl/lean-mlir.git git/lean-mlir || { log "clone failed"; exit 1; }
fi
[ -d git/ntp-toolkit/.git ] || git clone -q "$HOME/c1/git/ntp-toolkit" git/ntp-toolkit   # local copy of C1's clone
for s in $SNAPS; do
  [ -e run/BUDGET_STOP ] && { log "budget stop"; exit 3; }
  [ -e done/build.$s ] || { $S build.$s build -- bash bin/lm_build.sh "$s"; log "build $s: $(tail -1 build_times.csv)"; }
  [ -e run/BUDGET_STOP ] && { log "budget stop"; exit 3; }
  [ -e done/toolkit.$s ] || { $S toolkit.$s build -- bash bin/c1_toolkit.sh "$s"; log "toolkit $s done"; }
  if [ ! -e out/$s/pilot_build_all.json ] && [ ! -e done/extract.$s ]; then
    $S pilot.$s build -- python3 bin/lm_pilot.py "$s" >> logs/pilot.$s.log 2>&1
    log "pilot $s: $(tail -1 logs/pilot.$s.log | cut -c1-500)"
  fi
  if [ ! -e out/$s/xpilot.json ] && [ ! -e done/extract.$s ]; then
    $S xpilot.$s build -- python3 bin/lm_xpilot.py "$s" >> logs/xpilot.$s.log 2>&1
    log "xpilot $s: $(tail -1 logs/xpilot.$s.log | cut -c1-500)"
  fi
  [ -e run/STOP_AFTER_PILOT ] && { log "stop after pilots of $s (run/STOP_AFTER_PILOT)"; exit 0; }
done
for s in $SNAPS; do
  [ -e run/BUDGET_STOP ] && { log "budget stop"; exit 3; }
  [ -e done/extract.$s ] || $S extract.$s build -- python3 bin/lm_extract.py "$s" --workers 4 >> logs/extract.$s.log 2>&1
  log "extract $s: marker $([ -e done/extract.$s ] && echo yes || echo no)"
done
log "phase 1 finished"

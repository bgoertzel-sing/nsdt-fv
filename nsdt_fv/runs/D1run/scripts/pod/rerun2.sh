#!/bin/bash
# D1run recovery, second pass: the CPU jobs that rerun_cpu.sh could not start (rc 127: ~/c2/venv/bin/python dangling after the
# pod restart), now with ~/d1s0/venv312 (CPython 3.12.16 + ~/c2/venv site-packages). No GPU, no generation, nothing deleted.
cd ~/d1s0
[ -e recover/rerun2.started ] && { echo "already started"; exit 0; }
date -u +%FT%TZ > recover/rerun2.started
PY=~/d1s0/venv312/bin/python
export CUDA_VISIBLE_DEVICES= C1=~/d1/c1env C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1s0/nsdt_fv/n2
R=~/d1s0/step0; L=forensics/logs_r3; mkdir -p $L
run() { for x in "$@"; do set -- $x; $PY forensics.py $1 --stage $2 > $L/$1$2.log 2>&1; echo "$1 $2 rc=$? $(date -u +%FT%TZ)" >> $L/chains.txt; done; }
step0() {
  while [ ! -e cpu.exit ]; do sleep 20; done          # rerun_cpu.sh's n2_check (python3) must finish first
  $PY nsdt_fv/d1/run_step0.py report --root $R > step0_report_r2.log 2>&1; r4=$?
  echo "$(cat cpu.exit) | report rerun with venv312 rc=$r4 $(date -u +%FT%TZ)" > cpu.exit2
}
step0 &
run "parse 3" &
run "parse 4" &
run "parse 5" &
run "elab 4" "canary 4" &
run "proof 4" &
run "canary 3" "proof 3" &
run "canary 5" &
wait
$PY forensics.py sample > $L/sample.log 2>&1; echo "sample rc=$? $(date -u +%FT%TZ)" >> $L/chains.txt
echo "ALLDONE $(date -u +%FT%TZ)" >> $L/chains.txt

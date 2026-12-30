#!/bin/bash
# D1run recovery after the pod restart (~22:45Z 2026-12-30): rerun ONLY the CPU jobs lost at ~15:50Z, from the saved files.
# No GPU (CUDA hidden), no generation, no training. Nothing deleted: the partial step0 rows file is moved to ~/d1s0/recover/.
cd ~/d1s0
PY=~/c2/venv/bin/python
export CUDA_VISIBLE_DEVICES= C1=~/d1/c1env C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1s0/nsdt_fv/n2
R=~/d1s0/step0; L=forensics/logs_r2; mkdir -p $L recover
date -u +%FT%TZ > recover/rerun.started
step0() {
  [ -f $R/check/rows.jsonl ] && mv $R/check/rows.jsonl recover/step0_check_rows.partial_1550.jsonl
  python3 nsdt_fv/n2/n2_check.py --jobs $R/check/jobs.jsonl --out $R/check --workers 8 > step0_check_r2.log 2>&1; r3=$?
  $PY nsdt_fv/d1/run_step0.py report --root $R > step0_report.log 2>&1; r4=$?
  echo "jobs rc=0(15:3x, kept) check_gt rc=0(15:39, kept) check rc=$r3 report rc=$r4 $(date -u +%FT%TZ) (rerun after restart)" > cpu.exit
}
run() { for x in "$@"; do set -- $x; $PY forensics.py $1 --stage $2 > $L/$1$2.log 2>&1; echo "$1 $2 rc=$? $(date -u +%FT%TZ)" >> $L/chains.txt; done; }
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

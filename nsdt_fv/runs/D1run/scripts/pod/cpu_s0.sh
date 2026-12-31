#!/bin/bash
# Pod: step 0 CPU-only partial (answer 3): jobs, n2_check gt + step0, report on ~/d1s0/step0 at 7cadce8. No GPU.
cd ~/d1s0
PY=~/c2/venv/bin/python
export CUDA_VISIBLE_DEVICES= C1=~/d1/c1env C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1s0/nsdt_fv/n2
S="$PY nsdt_fv/d1/run_step0.py"; R=~/d1s0/step0
date -u +%FT%TZ > ~/d1s0/cpu.started
$S jobs --root $R --items ~/n2/prep/items.json > ~/d1s0/step0_jobs.log 2>&1; r1=$?
echo "jobs rc=$r1 $(date -u +%FT%TZ)" > ~/d1s0/cpu.progress
if [ $r1 -ne 0 ]; then echo "jobs rc=$r1 $(date -u +%FT%TZ)" > ~/d1s0/cpu.exit; exit 0; fi
python3 nsdt_fv/n2/n2_check.py --jobs ~/n2/prep/gt_jobs.jsonl --out $R/check_gt --workers 8 > ~/d1s0/step0_checkgt.log 2>&1; r2=$?
echo "jobs rc=$r1 check_gt rc=$r2 $(date -u +%FT%TZ)" > ~/d1s0/cpu.progress
python3 nsdt_fv/n2/n2_check.py --jobs $R/check/jobs.jsonl --out $R/check --workers 8 > ~/d1s0/step0_check.log 2>&1; r3=$?
$S report --root $R > ~/d1s0/step0_report.log 2>&1; r4=$?
echo "jobs rc=$r1 check_gt rc=$r2 check rc=$r3 report rc=$r4 $(date -u +%FT%TZ)" > ~/d1s0/cpu.exit

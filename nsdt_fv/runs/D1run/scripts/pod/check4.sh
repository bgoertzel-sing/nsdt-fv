#!/bin/bash
# D1run recovery: step 0 check, resume of the third run (killed by me at 23:29:16Z while the container sat at its memory limit).
# n2_check resumes per job from step0/check/rows.jsonl (3988 rows, all valid, checked by recover/validate_rows.py). 4 workers,
# C1_MEM_GUARD 0.35, watchdog recover/replwatch.sh. Then the report (README command) and the per-stage numbers.
cd ~/d1s0
[ -e recover/check4.started ] && { echo "already started"; exit 0; }
date -u +%FT%TZ > recover/check4.started
export CUDA_VISIBLE_DEVICES= C1=~/d1/c1env C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1s0/nsdt_fv/n2 C1_MEM_GUARD=0.35
setsid bash recover/replwatch.sh > recover/replwatch.out 2>&1 < /dev/null &
R=~/d1s0/step0
~/d1s0/py312/bin/python3.12 nsdt_fv/n2/n2_check.py --jobs $R/check/jobs.jsonl --out $R/check --workers 4 > step0_check_r4.log 2>&1; r3=$?
touch recover/check4.done
~/d1s0/venv312/bin/python nsdt_fv/d1/run_step0.py report --root $R > step0_report_final.log 2>&1; r4=$?
~/d1s0/venv312/bin/python step0_perstage.py --root $R > step0_perstage.log 2>&1; r5=$?
echo "check resume rc=$r3 report rc=$r4 perstage rc=$r5 $(cat recover/check4.started) to $(date -u +%FT%TZ)" > recover/check4.exit

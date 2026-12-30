#!/bin/bash
# D1run recovery, step 0 check, third attempt. The 23:01Z attempt (rerun_cpu.sh, 8 workers) died in the second pod restart
# at 23:09:17Z (rows to 23:08:51Z). Both restarts came while this check ran with 8 workers, so: wait until the forensics Lean
# chains are done, then 4 workers and a lower REPL start guard (C1_MEM_GUARD 0.35). Same jobs, same checker, same timeouts.
cd ~/d1s0
[ -e recover/check3.started ] && { echo "already started"; exit 0; }
date -u +%FT%TZ > recover/check3.started
while [ "$(cat forensics/logs_r3/chains.txt 2>/dev/null | wc -l)" -lt 9 ]; do sleep 30; done
R=~/d1s0/step0
[ -f $R/check/rows.jsonl ] && mv $R/check/rows.jsonl recover/step0_check_rows.partial_2309.jsonl
export CUDA_VISIBLE_DEVICES= C1=~/d1/c1env C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1s0/nsdt_fv/n2 C1_MEM_GUARD=0.35
date -u +%FT%TZ > recover/check3.running
~/d1s0/py312/bin/python3.12 nsdt_fv/n2/n2_check.py --jobs $R/check/jobs.jsonl --out $R/check --workers 4 > step0_check_r3.log 2>&1; r3=$?
echo "jobs rc=0 (15:35Z) check_gt rc=0 (15:39Z) check rc=$r3 (third run, 4 workers, $(cat recover/check3.running) to $(date -u +%FT%TZ))" > cpu.exit

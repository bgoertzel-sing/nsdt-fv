#!/bin/bash
# Pod: resume the D1 pilot in ~/d1/pilot on 7cadce8 (code ~/d1s0), then step 0's GPU part + checks + report
# if ~/d1s0/STEP0_OK exists (stub run verified) and the pilot ended (rc 0 or 3, not by STOP).
cd ~/d1s0
PY=~/c2/venv/bin/python
export C1=~/d1/c1env C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1s0/nsdt_fv/n2
rm -f ~/d1/pilot/STOP
date -u +%FT%TZ > ~/d1/pilot2.started
$PY nsdt_fv/d1/run_pilot.py --root ~/d1/pilot --snapshots ~/d1/snap --adapters ~/n3/run/adapters --answer-cap 6144 > ~/d1/pilot2.log 2>&1
rc=$?; echo "pilot rc=$rc $(date -u +%FT%TZ)" > ~/d1/pilot2.exit
if [ $rc -ne 0 ] && [ $rc -ne 3 ]; then echo "not started: pilot rc=$rc" > ~/d1s0/step0.exit; exit 0; fi
if [ -e ~/d1/pilot/STOP ] || grep -q '^STOPPED' ~/d1/pilot2.log; then echo "not started: pilot stopped by STOP" > ~/d1s0/step0.exit; exit 0; fi
for i in $(seq 1 60); do [ -e ~/d1s0/STEP0_OK ] && break; [ -e ~/d1s0/STEP0_NO ] && break; sleep 60; done
if [ ! -e ~/d1s0/STEP0_OK ]; then echo "not started: no STEP0_OK" > ~/d1s0/step0.exit; exit 0; fi
for i in $(seq 1 30); do m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1); [ "$m" -lt 500 ] && break; sleep 60; done
if [ "$m" -ge 500 ]; then echo "not started: GPU busy ($m MiB)" > ~/d1s0/step0.exit; exit 0; fi
S="$PY nsdt_fv/d1/run_step0.py"; R=~/d1s0/step0
date -u +%FT%TZ > ~/d1s0/step0.started
$S gen --root $R --snapshots ~/d1/snap --adapters ~/n3/run/adapters --answer-cap 6144 --obligations ~/c1/stream/obligations.jsonl > ~/d1s0/step0_gen.log 2>&1
rc=$?; echo "gen rc=$rc $(date -u +%FT%TZ)" > ~/d1s0/step0.gen_exit
if [ $rc -ne 0 ]; then echo "gen rc=$rc $(date -u +%FT%TZ)" > ~/d1s0/step0.exit; exit 0; fi
$S jobs --root $R --items ~/n2/prep/items.json > ~/d1s0/step0_jobs.log 2>&1; r1=$?
python3 nsdt_fv/n2/n2_check.py --jobs ~/n2/prep/gt_jobs.jsonl --out $R/check_gt --workers 8 > ~/d1s0/step0_checkgt.log 2>&1; r2=$?
python3 nsdt_fv/n2/n2_check.py --jobs $R/check/jobs.jsonl --out $R/check --workers 8 > ~/d1s0/step0_check.log 2>&1; r3=$?
$S report --root $R > ~/d1s0/step0_report.log 2>&1; r4=$?
echo "gen rc=0 jobs rc=$r1 check_gt rc=$r2 check rc=$r3 report rc=$r4 $(date -u +%FT%TZ)" > ~/d1s0/step0.exit

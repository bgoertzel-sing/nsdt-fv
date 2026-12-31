#!/bin/bash
# D1 checks on START 7cadce8, in ~/d1s0 (code, PYTHONPATH, roots). GPU hidden. C1=~/d1/c1env, --snapshots ~/d1/snap. No lake build.
cd ~/d1s0
PY=~/c2/venv/bin/python
export C1=~/d1/c1env C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1s0/nsdt_fv/n2 CUDA_VISIBLE_DEVICES=
mkdir -p preflight; S="$PY nsdt_fv/d1/run_step0.py"
run() { n=$1; shift; t0=$(date +%s); echo "== $n start $(date -u +%FT%TZ): $*" >> preflight/summary.txt
  ( eval "$@" ) > preflight/$n.log 2>&1; rc=$?; echo "== $n rc=$rc secs=$(( $(date +%s)-t0 ))" >> preflight/summary.txt; }
run c0_commit 'cat COMMIT; nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader'
run c1_config '(cd nsdt_fv/d1 && sha256sum -c CONFIG.sha256)'
run c2_pytest 'PYTHONPATH=$PYTHONPATH:$HOME/d1/pytest_shim $PY -m pytest -q -p no:cacheprovider nsdt_fv/tests/test_D1.py'
run c3_adapters 'grep adapter_model nsdt_fv/runs/N3/pod_outputs.sha256 | sha256sum -c'
run c8_evidence '(cd nsdt_fv/runs/D1 && sha256sum -c SHA256SUMS)'
run c7_gtcheck 'python3 nsdt_fv/n2/n2_check.py --jobs ~/n2/prep/gt_jobs.jsonl --out ~/d1s0/dry_gtcheck --workers 8'
for j in 3 4 5; do run c4_dry$j "$PY nsdt_fv/d1/run_pilot.py --root ~/d1s0/dry$j --snapshots ~/d1/snap --answer-cap 6144 --stub --limit 8 --stages $j --lean repl"; done
echo PILOTCHECKSDONE >> preflight/summary.txt
run c6_step0gen '$S gen --root ~/d1s0/dry0 --stub --snapshots ~/d1/snap --answer-cap 6144 --obligations ~/c1/stream/obligations.jsonl'
run c6_step0jobs '$S jobs --root ~/d1s0/dry0 --stub'
run c6_step0report '$S report --root ~/d1s0/dry0 --stub'
echo ALLDONE >> preflight/summary.txt

#!/bin/bash
# D1 pre-GPU checks (README "Before the GPU part"), commit $(cat ~/d1/COMMIT). No GPU: CUDA_VISIBLE_DEVICES empty.
cd ~/d1
PY=~/c2/venv/bin/python
export C1=~/c1 C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1/nsdt_fv/n2 CUDA_VISIBLE_DEVICES=
mkdir -p preflight; S="$PY nsdt_fv/d1/run_step0.py"
run() { n=$1; shift; t0=$(date +%s); echo "== $n start $(date -u +%FT%TZ): $*" >> preflight/summary.txt
  ( eval "$@" ) > preflight/$n.log 2>&1; rc=$?; echo "== $n rc=$rc secs=$(( $(date +%s)-t0 ))" >> preflight/summary.txt; }
run c1_config '(cd nsdt_fv/d1 && sha256sum -c CONFIG.sha256)'
run c2_pytest '$PY -m pytest -q nsdt_fv/tests/test_D1.py'
run c3_adapters 'grep adapter_model nsdt_fv/runs/N3/pod_outputs.sha256 | sha256sum -c'
run c7_gtcheck 'python3 nsdt_fv/n2/n2_check.py --jobs ~/n2/prep/gt_jobs.jsonl --out ~/d1/dry_gtcheck --workers 8'
run c6_step0gen '$S gen --root ~/d1/dry0 --stub --snapshots ~/c1/snap --answer-cap 6144 --obligations ~/c1/stream/obligations.jsonl'
for j in 3 4 5; do run c4_dry$j "$PY nsdt_fv/d1/run_pilot.py --root ~/d1/dry$j --snapshots ~/c1/snap --answer-cap 6144 --stub --limit 8 --stages $j --lean repl"; done
echo ALLDONE >> preflight/summary.txt

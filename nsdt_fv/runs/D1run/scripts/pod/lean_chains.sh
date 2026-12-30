#!/bin/bash
# Pod: D1run answer 3, Lean rechecks of the pilot's saved outputs (CPU only). Usage: lean_chains.sh
cd ~/d1s0
export CUDA_VISIBLE_DEVICES= C1=~/d1/c1env C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1s0/nsdt_fv/n2
P="$HOME/c2/venv/bin/python forensics.py"; L=forensics/logs
run() { for x in "$@"; do set -- $x; $P $1 --stage $2 > $L/$1$2.log 2>&1; echo "$1 $2 rc=$? $(date -u +%FT%TZ)" >> $L/chains.txt; done; }
run "elab 3" "canary 3" "proof 3" &
run "elab 4" "canary 4" &
run "proof 4" &
run "elab 5" "canary 5" &
wait
echo "ALLDONE $(date -u +%FT%TZ)" >> $L/chains.txt

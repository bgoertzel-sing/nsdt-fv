#!/bin/bash
# D1run: recompute every reported number from the committed outputs (offline, CPU-light, no Lean, no model, no GPU).
# Run from the repository root. Works on a scratch copy and compares each result with the committed file.
set -e
D=nsdt_fv/runs/D1run; T=$(mktemp -d); export PYTHONPATH=nsdt_fv/n2
cp -a $D/step0 $D/pilot $T/
gunzip -c $D/step0/check/jobs.jsonl.gz > $T/step0/check/jobs.jsonl
same() { python3 -c "import json,sys; a=json.load(open(sys.argv[1])); b=json.load(open(sys.argv[2])); print(('SAME    ' if a==b else 'DIFFERS ')+sys.argv[2])" "$1" "$2"; }
python3 nsdt_fv/d1/run_step0.py report --root $T/step0 > /dev/null;                 same $T/step0/report.json $D/step0/report.json
python3 $D/scripts/step0_per_stage.py --root $T/step0 > /dev/null;                    same $T/step0/report_per_stage.json $D/step0/report_per_stage.json
python3 $D/scripts/check_outcomes.py $T/step0 $T/check_outcomes.json > /dev/null;     same $T/check_outcomes.json $D/step0/check_outcomes.json
python3 -c "
import sys; from pathlib import Path; sys.path.insert(0, '.')
from nsdt_fv.d1 import run_pilot as RP, common as Q
cfg = Q.load_config(); root = Path(sys.argv[1])
RP.report(root, cfg, Q.Ledger(root / 'gpu_ledger.json', cfg['pilot']['max_gpu_hours']), False, None)" $T/pilot
same $T/pilot/report.json $D/pilot/report.json
same $T/pilot/reader_sample.json $D/pilot/reader_sample.json
python3 $D/scripts/popos/forensics_summary.py $D/forensics $D/pilot $T/summary.json > /dev/null; same $T/summary.json $D/forensics/summary.json
# review 1: timing rebuilt from gens, unit configs, prompts, ledgers and generator logs (not read from pace.json)
python3 $D/scripts/pace_recompute.py $D $T/pace;                                      same $T/pace/pace.json $D/forensics/pace.json
same $T/pace/overhead.json $D/forensics/overhead.json
# review 1: proof text in the prompts sent (U2), rerun transitions, pooled rates and the two sensitivity checks
python3 $D/scripts/prompt_proof_audit.py $D $T/prompt_proof_audit.json > /dev/null;  same $T/prompt_proof_audit.json $D/forensics/prompt_proof_audit.json
python3 $D/scripts/compare_check_runs.py $D $T/check_rerun_diff.json > /dev/null;    same $T/check_rerun_diff.json $D/recover/check_rerun_diff.json
python3 $D/scripts/step0_sensitivity.py --root $T/step0 --audit $T/prompt_proof_audit.json --resumed-from 3988 > /dev/null
same $T/step0/report_sensitivity.json $D/step0/report_sensitivity.json
(cd $D && sha256sum -c --quiet SHA256SUMS && echo "SHA256SUMS OK")
rm -rf $T

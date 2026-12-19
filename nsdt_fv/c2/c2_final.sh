#!/usr/bin/env bash
# C2 final step on the pod: report (c2_units.py report --final) and checksums of what stays on the pod.
set -u
C2=$HOME/c2; B=$C2/bin; PY=$C2/venv/bin/python
cd $C2
$PY $B/c2_units.py report --final > logs/report.log 2>&1 || exit 1
mkdir -p commit
cp prep/prompt_hashes.json prep/prompt_stats.json prep/guard.json prep/test_sets.json env.json unit_times.json commit/ 2>/dev/null
[ -e best_base.json ] && cp best_base.json commit/
cp base_hash.*.start base_hash.*.end commit/ 2>/dev/null
for d in check/*/; do u=$(basename $d); [ -e $d/summary.json ] && cp $d/summary.json commit/check_summary.$u.json; done
# adapters: every file of every epoch checkpoint
(cd adapters && find . -type f \( -name '*.safetensors' -o -name '*.json' \) | sort | xargs -r sha256sum) > commit/adapters.sha256
# generations and checks stay on the pod
(find gens check prep -type f | sort | xargs -r sha256sum) > commit/pod_outputs.sha256
touch done/final
echo final done

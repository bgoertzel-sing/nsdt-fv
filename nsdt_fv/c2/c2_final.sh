#!/usr/bin/env bash
# C2 final step on the pod: report (c2_units.py report --final) and checksums of what stays on the pod.
set -u
# C2 may name another root (the re-scoped ~/c2s); scripts and venv stay in ~/c2.
C2=${C2:-$HOME/c2}; B=$HOME/c2/bin; PY=$HOME/c2/venv/bin/python
export C2
cd $C2
$PY $B/c2_units.py report --final > logs/report.log 2>&1 || exit 1
mkdir -p commit
cp prep/prompt_hashes.json prep/prompt_stats.json prep/guard.json prep/test_sets.json env.json unit_times.json commit/ 2>/dev/null
[ -e best_base.json ] && cp best_base.json commit/
[ -e budget.json ] && cp budget.json commit/
cp logs/queue.driver.log logs/checkloop.driver.log logs/c2_queue.driver.log logs/c2_checkloop.driver.log commit/ 2>/dev/null
cp base_hash.*.start base_hash.*.end commit/ 2>/dev/null
for d in check/*/; do u=$(basename $d); [ -e $d/summary.json ] && cp $d/summary.json commit/check_summary.$u.json; done
# adapters: every file of every epoch checkpoint
(cd adapters && find . -type f \( -name '*.safetensors' -o -name '*.json' \) | sort | xargs -r sha256sum) > commit/adapters.sha256
# generations and checks stay on the pod
(find gens check prep -type f | sort | xargs -r sha256sum) > commit/pod_outputs.sha256
touch done/final
echo final done

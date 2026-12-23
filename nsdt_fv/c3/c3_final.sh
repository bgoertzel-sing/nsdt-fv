#!/usr/bin/env bash
# C3 order: final step on the pod. Reports (G1: c2_units.py report with C2=~/c3/g1; C3: c3_report.py --final) and
# everything the repository receives, gathered in ~/c3/commit: reports, the cap check, prep summaries (evaluation subset
# with seed and ids, training pool, guard), driver logs, unit times, training logs, check summaries, and sha256 lists of
# what stays on the pod (generations, check rows, adapters).
set -u
H=$HOME; C3=$H/c3; B=$C3/bin; PY=$H/c2/venv/bin/python; G=$C3/g1; R=$C3/run; O=$C3/commit
export C1=$H/c1 C0=$H/c0
mkdir -p $O/g1 $O/run $O/capcheck $O/prep
C2=$G C2_BASES=Qwen/Qwen3-1.7B $PY $B/c2_units.py report --final > $G/logs/report.log 2>&1 || { echo "G1 report failed"; exit 1; }
$PY $B/c3_report.py --final > $R/logs/report.log 2>&1 || { echo "C3 report failed"; exit 1; }
cp $G/commit/c2_report.json $G/commit/c2_report.md $G/commit/c2_table.md $G/budget.json $G/unit_times.json $O/g1/ 2>/dev/null
cp $R/commit/c3_report.json $R/commit/c3_report.md $R/unit_times.json $O/run/ 2>/dev/null
cp $C3/cap.json $C3/capcheck/summary.*.json $C3/capcheck/prompts16_ids.json $O/capcheck/
cp $C3/prep/eval_sets.json $C3/prep/pool.json $C3/prep/guard.json $O/prep/
cp $C3/logs/queue.driver.log $C3/logs/checkloop.driver.log $O/ 2>/dev/null
cp $H/c2/env.json $O/env.json
for root in g1 run; do
  for d in $C3/$root/check/*/; do u=$(basename $d); [ -e $d/summary.json ] && cp $d/summary.json $O/$root/check_summary.$u.json; done
  (cd $C3/$root && find adapters -name done.json -o -name state.json | sort | while read f; do echo "== $f"; cat $f; echo; done) > $O/$root/train_logs.txt
  (cd $C3/$root && find adapters -type f \( -name '*.safetensors' -o -name '*.json' \) | sort | xargs -r sha256sum) > $O/$root/adapters.sha256
  (cd $C3/$root && find gens check cfg -type f | sort | xargs -r sha256sum) > $O/$root/pod_outputs.sha256
done
(cd $C3 && sha256sum prep/*.jsonl.gz prep/*.jsonl) > $O/prep/prep_files.sha256
touch $C3/done/final; echo final done

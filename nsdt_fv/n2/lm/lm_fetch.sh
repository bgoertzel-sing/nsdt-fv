#!/usr/bin/env bash
# N2 lean-mlir prep (pop-os side, new): copy what the repository keeps (ids, hashes, counts, times; no Lean source
# text) from the pod's ~/n2/lm into nsdt_fv/runs/N2/leanmlir/, with the pod-side sha256 of every copied file in
# pod_outputs.sha256 (checked after the copy). Missing files are listed, not an error.
# Usage (from nsdt_fv/): bash n2/lm/lm_fetch.sh
set -u
cd "$(dirname "$0")/../.." || exit 1
OUT=runs/N2/leanmlir
mkdir -p "$OUT/pod"
FILES="build_times.csv cpu_steps.csv toolkit_builds.csv snapshots.tsv run/cpu_live.json run/BUDGET_STOP
 logs/measure.lean-mlir@w1.json logs/measure.lean-mlir@w2.json logs/guard.log logs/queue.log logs/post.log
 out/lean-mlir@w1/extract_summary.json out/lean-mlir@w2/extract_summary.json
 out/lean-mlir@w1/pilot_build_all.json out/lean-mlir@w2/pilot_build_all.json
 out/lean-mlir@w1/modules.json out/lean-mlir@w2/modules.json
 commit/stream_summary.json commit/stream_summary_run1.json commit/guard_summary.json commit/guard_summary_run1.json
 commit/guard_drop_run1.json commit/stream_manifest.jsonl.gz commit/t7_sample.json
 check/baseline/summary.json finer_pilot/summary.json finer/summary.json
 commit/n1/counts.json commit/n1/guard.json commit/n1/pool_u1.json commit/n1/finer_manifest.jsonl.gz
 commit/sets/candidate_sets.json commit/sets/canary_sample.json commit/sets/canary_result.json
 commit/sets/n3_leanmlir_sets.json check/canary_whole/summary.json check/canary_finer_gt/summary.json
 check/canary_finer_sorry/summary.json"
present=$(bash c0/jhssh.sh "cd ~/n2/lm && for f in $(echo $FILES); do [ -f \"\$f\" ] && echo \"\$f\"; done")
: > "$OUT/pod_outputs.sha256"
for f in $present; do
  dst="$OUT/pod/$(echo "$f" | tr '/' '_')"
  bash c0/jhssh.sh "cat ~/n2/lm/$f" > "$dst"
  want=$(bash c0/jhssh.sh "sha256sum ~/n2/lm/$f" | cut -d' ' -f1)
  got=$(sha256sum "$dst" | cut -d' ' -f1)
  [ "$want" = "$got" ] || echo "SHA MISMATCH $f"
  echo "$want  ~/n2/lm/$f" >> "$OUT/pod_outputs.sha256"
done
for f in $FILES; do echo " $present " | grep -q " $f " || true; done
echo "copied: $(echo $present | wc -w) files"

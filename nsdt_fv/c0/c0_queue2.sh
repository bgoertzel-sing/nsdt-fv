#!/usr/bin/env bash
# C0 measurement queue (pod side, launched with launch.sh after c0_queue.sh): fast checker with cached prefix
# environments on the repositories that passed the build step (REPOS).
#   warm-up (page cache; discarded) -> sweep over parallel checkers P in SWEEP on the same 8 tasks per repository
#   (48 checks per repository) -> best P = most checks/hour whose peak REPL RSS stays under 80% of the memory limit
#   -> final run on every task of REPOS at that P (the reported throughput) -> T6: the same 200 sampled candidates
#   (seed 0) checked twice, in two separate runs with fresh REPL processes -> c0_collect.py.
# Every run is skipped when its done marker exists ($C0/done/fast.<run>); P is re-derived from the sweep summaries.
set -u
C0=${C0:-$HOME/c0}
B=$C0/bin
REPOS=${REPOS:-clean,iris-lean,lean-formal-reasoning-program,capless-lean}
SWEEP=${SWEEP:-4 8 12 16}
while [ ! -e "$C0/done/queue1" ]; do sleep 30; done
run() { [ -e "$C0/done/fast.$1" ] || python3 -W ignore "$B/c0_fast.py" --run-id "$@" > "$C0/logs/fast.$1.log" 2>&1; }
run warm --workers 4 --repos "$REPOS" --tasks-per-repo 2
for p in $SWEEP; do run "sweep$p" --workers "$p" --repos "$REPOS" --tasks-per-repo 8; done
P=$(python3 - "$C0" $SWEEP <<'EOF'
import json, sys
c0, ps = sys.argv[1], sys.argv[2:]
best = None
for p in ps:
    s = json.load(open(f"{c0}/fast/sweep{p}/summary.json"))
    if s['peak_repl_rss_bytes'] > 0.8 * s['mem_max_bytes']:
        continue
    if best is None or s['checks_per_hour'] > best[1]:
        best = (p, s['checks_per_hour'])
print(best[0])
EOF
)
# FINAL_P overrides the sweep's choice (set after the P=12 full run lost the container; see C0 notes)
P=${FINAL_P:-$P}
echo "$(date -u +%FT%TZ) chosen P=$P"
echo "$P" > "$C0/chosen_P"
run "final$P" --workers "$P" --repos "$REPOS"
run t6a --workers "$P" --repos "$REPOS" --sample 200 --seed 0
run t6b --workers "$P" --repos "$REPOS" --sample 200 --seed 0
python3 "$B/c0_collect.py" > "$C0/logs/collect.log" 2>&1
touch "$C0/done/queue2"

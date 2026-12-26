#!/usr/bin/env bash
# N4A pod, second pass (launched detached; waits for the first queue to finish): keeps the first pass's lean-regex result
# (regex/ project) as out/lean-regex.pass1, removes the extract markers of the candidates extracted before the fallback
# port (cedar-spec, lean4lean, cslib) and lean-regex's build + extract markers (rebuilt as correctness/), then runs the
# queue on queue2.tsv. Log: ~/n4a/logs/pass2.log
set -u
N4A=${N4A:-$HOME/n4a}
ts() { date -u +%FT%TZ; }
while [ ! -e "$N4A/queue.finished" ]; do sleep 30; done
echo "$(ts) pass2: first queue finished"
cp "$N4A/queue.tsv" "$N4A/queue1.tsv"
rm -rf "$N4A/out/lean-regex.pass1"; cp -r "$N4A/out/lean-regex" "$N4A/out/lean-regex.pass1"
rm -f "$N4A/done/lean-regex.build" "$N4A/done/lean-regex.extract"
for n in cedar-spec lean4lean cslib; do rm -f "$N4A/done/$n.extract"; done
grep -v '^#' "$N4A/queue2.tsv" > "$N4A/queue.tsv"
echo "$(ts) pass2: queue start"
bash "$N4A/bin/pod_queue.sh" >> "$N4A/logs/queue.log" 2>&1
echo "$(ts) pass2: done"
touch "$N4A/pass2.finished"

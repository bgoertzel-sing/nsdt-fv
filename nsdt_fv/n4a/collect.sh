#!/usr/bin/env bash
# N4A: copy the pod's results (no source text: build/extraction outcomes, times, counts, logs of the build steps) into
# runs/N4A/pod, with sha256 of every pod file copied. Run from the repository root:  bash nsdt_fv/n4a/collect.sh
set -eu
J="bash nsdt_fv/c0/jhssh.sh"
D=nsdt_fv/runs/N4A/pod
mkdir -p "$D"
$J 'cd ~/n4a && tar czf /tmp/n4a_collect.tgz build_times.csv queue.tsv out/*/result.json out/*/build.json out/*/extract.json logs/queue.log logs/ka_pod.log $(ls logs/watchdog.log 2>/dev/null) bin/pod_try.sh bin/pod_queue.sh bin/fallback_extract_n4a.lean && sha256sum /tmp/n4a_collect.tgz' > "$D/bundle.sha256"
$J 'cat /tmp/n4a_collect.tgz' > "$D/bundle.tgz"
( cd "$D" && tar xzf bundle.tgz && rm bundle.tgz )
# per-candidate log tails of the build (Lake progress lines and errors only, no source)
for n in $(ls "$D/out"); do
  $J "tail -n 5 ~/n4a/logs/$n.build.log 2>/dev/null; grep -h -m 5 -E '^error' ~/n4a/logs/$n.build.log ~/n4a/logs/$n.mod.log ~/n4a/logs/$n.fallback.log 2>/dev/null" | cut -c1-300 > "$D/out/$n/log_tail.txt" || true
done
echo "collected $(ls "$D/out" | wc -l) candidates into $D"

#!/usr/bin/env bash
# N2 lean-mlir prep (new, not a copy): timed measurement build of one snapshot, used when Mathlib's cache is empty for
# the snapshot's Mathlib rev (so 'lake build' compiles Mathlib from source). It runs the last step of c1_build.sh's
# deps_and_build ('lake build' in the snapshot, after prefetch_revs.py already ran) for at most <seconds> wall time
# through lm_step.py (nice -n 19, taskset on 4 CPUs, LEAN_NUM_THREADS=4; CPU seconds in cpu_steps.csv), then records
# the last Lake progress line [k/N] and the per-package counts of built modules in logs/measure.<snap>.json.
# Usage (detached): setsid nohup bash ~/n2/lm/bin/lm_measure.sh <snap> <seconds> >> ~/n2/lm/logs/queue.log 2>&1 < /dev/null &
set -u
export C1=$HOME/n2/lm C0=$HOME/c0 LEAN_NUM_THREADS=4 LM_CPUS=${LM_CPUS:-20-23}
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C1/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'
snap=$1; secs=$2
cd "$C1" || exit 1
echo $$ > run/driver.pid
echo build > run/phase
log=logs/measure.$snap.log
echo "$(date -u +%FT%TZ) measure $snap for $secs s (pid $$)"
( cd "snap/$snap" && python3 "$C1/bin/lm_step.py" measure.$snap build -- timeout "$secs" lake build ) >> "$log" 2>&1
python3 - "$snap" "$log" <<'EOF'
import json, re, sys, collections
snap, log = sys.argv[1], sys.argv[2]
txt = open(log, errors='replace').read()
prog = re.findall(r'\[(\d+)/(\d+)\]', txt)
built = re.findall(r'Built (\S+) \(([0-9.]+)(m?s)\)', txt)
per = collections.Counter(b[0].split('.')[0] for b in built)
sec = collections.Counter()
for b in built:
    sec[b[0].split('.')[0]] += float(b[1]) / (1000 if b[2] == 'ms' else 1)
out = {'snapshot': snap, 'last_progress': [int(x) for x in prog[-1]] if prog else None,
       'max_k': max((int(k) for k, _ in prog), default=0), 'N': max((int(n) for _, n in prog), default=0),
       'built_lines': len(built), 'built_by_package': dict(per),
       'module_wall_s_by_package': {k: round(v, 1) for k, v in sec.items()}}
open(f'logs/measure.{snap}.json', 'w').write(json.dumps(out, indent=1))
print(json.dumps(out))
EOF
echo "$(date -u +%FT%TZ) measure $snap done"

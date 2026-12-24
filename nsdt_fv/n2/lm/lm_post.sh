#!/usr/bin/env bash
# N2 lean-mlir prep queue, phase 2 (new, not a copy; steps follow c1/c1_final.sh and n1/n1_queue.sh): after both
# snapshots are extracted (done/extract.lean-mlir@w{1,2}): stream -> guard (-> stream without the guard's wake drops
# -> guard), the w1 REPL, the baseline tactic list on the test obligations (+ C1's per-snapshot canaries), N1's finer
# extraction (pilot on the first 40 parents, then all), lm_collect.py (manifest, counts, L1 guard with injected
# leaks), lm_sets.py prepare, the canary re-checks in fresh processes, lm_sets.py freeze. Each step through lm_step.py
# (phase 'post', nice -n 19, taskset 4 CPUs) with a done marker done/post.<step>.
# Launch: setsid nohup bash ~/n2/lm/bin/lm_post.sh >> ~/n2/lm/logs/post.log 2>&1 < /dev/null &
set -u
export C1=$HOME/n2/lm C0=$HOME/c0 LEAN_NUM_THREADS=4 LM_CPUS=${LM_CPUS:-20-23} C1_REPOS=lean-mlir
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C1/tmp PYTHONPATH=$C1/code
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'
W=${LM_WORKERS:-3}
cd "$C1" || exit 1
echo $$ > run/driver.pid
echo post > run/phase
S="python3 $C1/bin/lm_step.py"
L=$C1/logs
log() { echo "$(date -u +%FT%TZ) $*"; }
step() { local name=$1; shift; [ -e done/post.$name ] && { log "skip $name"; return 0; }
  log "start $name"; $S post.$name post -- "$@"; local rc=$?; log "end $name rc $rc"
  [ $rc -eq 0 ] && touch done/post.$name; return $rc; }
for s in lean-mlir@w1 lean-mlir@w2; do [ -e done/extract.$s ] || { log "missing extract.$s"; exit 1; }; done
[ -d code/nsdt_fv ] || cp -r "$HOME/c1/code" code
mkdir -p commit jobs check
cd code || exit 1
step stream1 bash -c "python3 -m nsdt_fv.eval.c1 stream --fresh --commit-dir $C1/commit > $L/stream1.log 2>&1" || exit 1
step guard1 bash -c "python3 -m nsdt_fv.eval.c1 guard --commit-dir $C1/commit > $L/guard1.log 2>&1" || exit 1
n=$(python3 -c "import json;print(len(json.load(open('$C1/stream/guard_drop.json'))['drop_wake']))")
log "guard 1 drop list: $n"
if [ "$n" -gt 0 ]; then
  [ -e done/post.stream2 ] || { cp $C1/commit/guard_summary.json $C1/commit/guard_summary_run1.json
    cp $C1/stream/guard_drop.json $C1/commit/guard_drop_run1.json; cp $C1/commit/stream_summary.json $C1/commit/stream_summary_run1.json; }
  step stream2 bash -c "python3 -m nsdt_fv.eval.c1 stream --commit-dir $C1/commit > $L/stream2.log 2>&1" || exit 1
  step guard2 bash -c "python3 -m nsdt_fv.eval.c1 guard --commit-dir $C1/commit > $L/guard2.log 2>&1" || exit 1
fi
cd "$C1"
tc1=$(tr -d '[:space:]' < snap/lean-mlir@w1/lean-toolchain)
step repl_w1 bash bin/lm_repl_setup.sh "$tc1"
# baseline tactic list on the test obligations (the N3 sets need triviality of test items only) + C1's canaries
python3 - <<'EOF'
import json, os
C1 = os.environ['C1']
test = {json.loads(x)['id'] for x in open(f'{C1}/stream/obligations.jsonl') if json.loads(x)['split'] == 'test'}
n = 0
with open(f'{C1}/jobs/baseline_test.jsonl', 'w') as f:
    for x in open(f'{C1}/jobs/baseline.jsonl'):
        j = json.loads(x)
        if j['job'].startswith('canary_') or j['job'][2:] in test:
            f.write(x); n += 1
print('baseline_test jobs', n)
EOF
step baseline python3 bin/c1_check.py --jobs jobs/baseline_test.jsonl --out check/baseline --workers $W >> $L/check_baseline.log 2>&1
step finer_pilot bash -c "python3 bin/n1_finer.py extract --out $C1/finer_pilot --workers $W --limit 40 >> $L/finer_pilot.log 2>&1"
log "finer pilot: $(cat finer_pilot/summary.json 2>/dev/null | tr -d '\n' | cut -c1-300)"
[ -e run/STOP_AFTER_FINER_PILOT ] && { log "stop after finer pilot"; exit 0; }
step finer bash -c "python3 bin/n1_finer.py extract --out $C1/finer --workers $W >> $L/finer.log 2>&1"
[ -e finer/complete ] || { log "finer incomplete"; exit 1; }
step collect python3 bin/lm_collect.py manifest --extract $C1/finer --out $C1/commit/n1
step sets_prepare python3 bin/lm_sets.py prepare
step canary_whole python3 bin/c1_check.py --jobs jobs/canary_whole_jobs.jsonl --out check/canary_whole --workers 2
step canary_finer_gt python3 bin/n1_finer.py recheck --items jobs/canary_finer_gt.jsonl --out check/canary_finer_gt --workers 2
step canary_finer_sorry python3 bin/n1_finer.py recheck --items jobs/canary_finer_sorry.jsonl --out check/canary_finer_sorry --workers 2
step sets_freeze python3 bin/lm_sets.py freeze
log "phase 2 finished"

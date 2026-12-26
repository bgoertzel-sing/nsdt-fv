#!/usr/bin/env bash
# N4B GPU queue on the pod (order t-2026-12-26-nsdt-fv-n4b-pilot; docs/N_PLAN.md section 7a). N3's queue (n3/n3_queue.sh)
# with N3's code and recipe unchanged (c3_train.py: LoRA r 32 / alpha 64 on all layers, lr 1e-4, 2 epochs, batch 2 x 8,
# max length 5,120, no_think, each stage from the previous stage's adapter; c3_gen.py in N3's single-request mode: no
# reasoning, temperature 0.6, top-p 0.95, answer cap ~/c3/cap.json, 8 samples, adapter merged per unit), curated context.
# Every row generates for every test item of both stages (~/n4b/prep/gen_order.jsonl.gz, the seeded order of sets.json).
#   0  frozen base row (generation seed 0, as C3/N3)
#   order 1 (training seed 1): train lean4lean (seed 101), row 1 (gen seed 101); train FLT from that adapter (seed 102), row 2 (102)
#   order 2 (training seed 2): train FLT (seed 201), row 1 (201); train lean4lean from that adapter (seed 202), row 2 (202)
# Done markers ~/n4b/run/done; generation resumes by prompt id, training after the last finished epoch. Driver log
# ~/n4b/logs/queue.driver.log; unit logs ~/n4b/run/logs; wall minutes ~/n4b/run/unit_times.json. Stops before the next
# unit when ~/n4b/queue.stop exists. Refuses to start unless the guard passes on both training sets, the sets are frozen
# and ~/n4b/amendment.commit names the committed N_PLAN amendment.
set -u
H=$HOME; N=$H/n4b; PY=$H/c2/venv/bin/python; R=$N/run; P=$N/prep
export HF_HOME=$H/c2/hf MPLBACKEND=Agg TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 VLLM_NO_USAGE_STATS=1
export VLLM_USE_FLASHINFER_SAMPLER=0 C2_REQUIRE_VLLM=1 C1=$N C0=$H/c0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
BASE=Qwen/Qwen3-1.7B; S=qwen3-1.7b
CAP=$($PY -c "import json;print(json.load(open('$H/c3/cap.json'))['answer_cap'])") || exit 1
log() { echo "$(date -u +%FT%TZ) $*"; }
stop() { [ -e $N/queue.stop ] && { log "queue.stop: stopping before $1"; exit 0; }; }
mkdir -p $R/done $R/logs $R/gens $R/cfg $R/adapters $R/merged
[ -e $N/done/sets ] || { log "sets not frozen"; exit 1; }
$PY -c "import json,sys;sys.exit(0 if json.load(open('$P/guard.json'))['passes'] is True else 1)" || { log "L1 guard did not pass: not starting"; exit 1; }
[ -s $N/amendment.commit ] || { log "no amendment commit recorded: not starting"; exit 1; }
log "amendment commit $(cat $N/amendment.commit)"
ut() {  # ut <unit> <start|end>
  $PY - "$R" "$1" "$2" <<'EOF'
import json, sys, time, os
root, u, ev = sys.argv[1:4]
p = os.path.join(root, 'unit_times.json'); d = json.load(open(p)) if os.path.exists(p) else {}
r = d.setdefault(u, {'minutes': 0.0, 'sessions': 0})
if ev == 'start': r['open'] = time.time(); r['sessions'] += 1
elif r.get('open'): r['minutes'] = round(r['minutes'] + (time.time() - r.pop('open')) / 60, 2)
json.dump(d, open(p + '.tmp', 'w'), indent=1); os.replace(p + '.tmp', p)
EOF
}
count() {  # count <prompts> <gens dir> -> "missing=<ids with fewer than their n samples> of <ids>"
  $PY - "$1" "$2" <<'EOF'
import gzip, json, sys, glob
from collections import Counter
want = {}
for l in gzip.open(sys.argv[1], 'rt'):
    r = json.loads(l); want[r['id']] = r.get('n', 8)
c = Counter()
for f in glob.glob(sys.argv[2] + '/chunk_*.jsonl.gz'):
    for l in gzip.open(f, 'rt'):
        c[json.loads(l)['id']] += 1
print(f"missing={sum(1 for i, n in want.items() if c[i] < n)} of {len(want)}")
EOF
}
gcfg() {  # gcfg <unit> <gen seed> [adapter] -> config path
  $PY - "$BASE" "$R" "$1" "$2" "${3:-}" "$CAP" "$P" <<'EOF'
import json, sys, os
b, R, u, seed, lora, cap, P = sys.argv[1:8]
cfg = {'model': b, 'lora': lora or None, 'lora_rank': 64, 'prompts': f'{P}/gen_order.jsonl.gz',
       'out_dir': f'{R}/gens/{u}', 'n': 8, 'temperature': 0.6, 'top_p': 0.95, 'max_tokens': int(cap),
       'max_prompt_tokens': 4096, 'gpu_mem_util': 0.90, 'max_num_seqs': 128, 'dtype': 'bfloat16', 'chunk': 64,
       'seed': int(seed), 'raw_every': 64, 'lib_dir': os.path.expanduser('~/c3/bin'), 'enable_thinking': False,
       'enforce_eager': True}
if lora:
    cfg['merge_dir'] = f'{R}/merged/{u}'
json.dump(cfg, open(f'{R}/cfg/{u}.json', 'w'), indent=1)
print(f'{R}/cfg/{u}.json')
EOF
}
rungen() {  # rungen <unit> <gen seed> [adapter]
  local u=$1 sd=$2 lora=${3:-}
  [ -e $R/done/gen.$u ] && return 0
  stop $u
  local cfg; cfg=$(gcfg $u $sd $lora) || return 1
  log "UNIT $u start"; ut $u start
  $PY $H/c3/bin/c3_gen.py $cfg >> $R/logs/$u.log 2>&1; local rc=$?
  ut $u end
  local cv; cv=$(count $P/gen_order.jsonl.gz $R/gens/$u)
  log "UNIT $u end rc=$rc $cv"
  case "$cv" in missing=0\ *) [ $rc -ne 0 ] && log "UNIT $u: complete but exit code $rc (see logs/$u.log)"
                               rm -rf $R/merged/$u; touch $R/done/gen.$u; return 0 ;; esac
  log "UNIT $u INCOMPLETE"; return 1
}
trainunit() {  # trainunit <unit> <train file> <out dir> <init adapter or ""> <seed>
  local u=$1 train=$2 out=$3 init=$4 seed=$5 cfg=$R/cfg/$1.json
  [ -e $R/done/train.$u ] && return 0
  stop $u
  $PY - "$BASE" "$cfg" "$out" "$train" "$init" "$seed" <<'EOF'
import json, os, sys
b, cp, out, train, init, seed = sys.argv[1:7]
cfg = {'model': b, 'train': train, 'out_dir': out, 'init_adapter': init or None, 'no_think': True, 'r': 32, 'alpha': 64,
       'layers_top_fraction': None, 'dropout': 0.05, 'lr': 1e-4, 'epochs': 2, 'max_seq': 5120, 'batch': 2,
       'grad_accum': 8, 'dtype': 'bfloat16', 'seed': int(seed)}
if os.path.exists(cp):          # keep a batch change made after an OOM
    old = json.load(open(cp)); cfg.update(batch=old.get('batch', 2), grad_accum=old.get('grad_accum', 8))
json.dump(cfg, open(cp, 'w'), indent=1)
EOF
  log "UNIT $u start"; ut $u start
  $PY $H/c3/bin/c3_train.py $cfg >> $R/logs/$u.log 2>&1; local rc=$?
  if [ $rc -ne 0 ] && grep -q "OutOfMemoryError\|CUDA out of memory" $R/logs/$u.log; then
    log "UNIT $u: CUDA OOM at batch 2 x 8; retrying at batch 1 x 16 (resumes after the last finished epoch)"
    $PY -c "import json;c=json.load(open('$cfg'));c.update(batch=1,grad_accum=16);json.dump(c,open('$cfg','w'),indent=1)"
    $PY $H/c3/bin/c3_train.py $cfg >> $R/logs/$u.log 2>&1; rc=$?
  fi
  ut $u end; log "UNIT $u end rc=$rc"
  if [ $rc -eq 0 ] && [ -e $out/done.json ]; then touch $R/done/train.$u; return 0; fi
  log "UNIT $u INCOMPLETE"; return 1
}

rungen ${S}__base__r0 0 || exit 1
for o in 1 2; do
  if [ $o -eq 1 ]; then first=lean4lean; second=FLT; else first=FLT; second=lean4lean; fi
  a1=$R/adapters/order$o/s1; a2=$R/adapters/order$o/s2
  trainunit ${S}__order${o}__s1-${first}__train $P/train_$first.jsonl.gz $a1 "" $((100 * o + 1)) || exit 1
  rungen ${S}__order${o}__r1 $((100 * o + 1)) $a1 || exit 1
  trainunit ${S}__order${o}__s2-${second}__train $P/train_$second.jsonl.gz $a2 $a1 $((100 * o + 2)) || exit 1
  rungen ${S}__order${o}__r2 $((100 * o + 2)) $a2 || exit 1
  touch $R/done/order$o; log "order $o done"
done
touch $R/done/queue; log "queue done"


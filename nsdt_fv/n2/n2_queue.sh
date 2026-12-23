#!/usr/bin/env bash
# N2 order t-2026-12-23-nsdt-fv-n2-g1-retry: the GPU queue on the pod (docs/N_PLAN.md sections 2, 2a). Every step is
# skipped when its done marker exists; generation resumes by prompt id (c3_gen.py), training after the last finished
# epoch (c3_train.py). C3's G1 recipe and code unchanged (Qwen/Qwen3-1.7B; pass@8, temperature 0.6, top-p 0.95,
# reasoning budget 2,048 with budget forcing, answer cap from ~/c3/cap.json; B6 = LoRA r32 on all layers, 2 epochs).
#   0 prep     n2_prep.py (prompts, training file, items, canary jobs, L1 guard; finer query embeddings on the GPU)
#   1 B6-train on ~/n2/prep/train_b6.jsonl.gz (train_whole + train_finer of runs/N2/sets.json)
#   2 B6 curated, 3 B6 retrieved (adapter merged per mode, as C3)
#   4 B0 curated and B1 retrieved in four interleaved quarters of the seeded order: B0 q1, B1 q1, B0 q2, ... (each
#     unit's quarters write into the unit's one gens directory; a quarter is done when every id of it has 8 samples)
# Driver log ~/n2/logs/queue.driver.log; unit logs ~/n2/g1/logs; wall minutes ~/n2/g1/unit_times.json.
# Stops before the next unit when ~/n2/queue.stop exists.
set -u
H=$HOME; N2=$H/n2; B=$N2/bin; PY=$H/c2/venv/bin/python; G=$N2/g1; P=$N2/prep
export HF_HOME=$H/c2/hf MPLBACKEND=Agg TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 VLLM_NO_USAGE_STATS=1
export VLLM_USE_FLASHINFER_SAMPLER=0 C2_REQUIRE_VLLM=1 C1=$H/c1 C0=$H/c0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
BASE=Qwen/Qwen3-1.7B; S=qwen3-1.7b
CAP=$($PY -c "import json;print(json.load(open('$H/c3/cap.json'))['answer_cap'])") || exit 1
log() { echo "$(date -u +%FT%TZ) $*"; }
stop() { [ -e $N2/queue.stop ] && { log "queue.stop: stopping before $1"; exit 0; }; }
mkdir -p $G/done $G/logs $G/gens $G/cfg $G/adapters $N2/done
ut() {  # ut <unit> <start|end>
  $PY - "$G" "$1" "$2" <<'EOF'
import json, sys, time, os
root, u, ev = sys.argv[1:4]
p = os.path.join(root, 'unit_times.json'); d = json.load(open(p)) if os.path.exists(p) else {}
r = d.setdefault(u, {'minutes': 0.0, 'sessions': 0})
if ev == 'start': r['open'] = time.time(); r['sessions'] += 1
elif r.get('open'): r['minutes'] = round(r['minutes'] + (time.time() - r.pop('open')) / 60, 2)
json.dump(d, open(p + '.tmp', 'w'), indent=1); os.replace(p + '.tmp', p)
EOF
}
covered() {  # covered <prompts.jsonl.gz> <gens dir> -> "missing=<ids lacking 8 samples> of <ids>"
  $PY - "$1" "$2" <<'EOF'
import gzip, json, sys, glob
from collections import Counter
want = [json.loads(l)['id'] for l in gzip.open(sys.argv[1], 'rt')]
c = Counter()
for f in glob.glob(sys.argv[2] + '/chunk_*.jsonl.gz'):
    for l in gzip.open(f, 'rt'):
        c[json.loads(l)['id']] += 1
print(f"missing={sum(1 for i in want if c[i] < 8)} of {len(want)}")
EOF
}
gcfg() {  # gcfg <unit> <prompts> <out unit dir> [adapter]   (C3 G1's gcfg, prompts and unit given)
  $PY - "$BASE" "$G/cfg/$1.json" "$2" "$G/gens/$3" "$CAP" "${4:-}" "$G" <<'EOF'
import json, sys, os
b, cp, prompts, out, cap, lora, G = sys.argv[1:8]
cfg = {'model': b, 'lora': lora or None, 'lora_rank': 32, 'prompts': prompts, 'out_dir': out, 'n': 8,
       'temperature': 0.6, 'top_p': 0.95, 'max_tokens': None, 'think_budget': 2048, 'answer_budget': int(cap),
       'max_prompt_tokens': 4096, 'gpu_mem_util': 0.90, 'max_num_seqs': 128, 'dtype': 'bfloat16', 'chunk': 32,
       'seed': 0, 'raw_every': 16, 'lib_dir': os.path.expanduser('~/c3/bin')}
if lora:
    cfg['merge_dir'] = f"{G}/merged/{os.path.basename(out)}"
json.dump(cfg, open(cp, 'w'), indent=1)
print(cp)
EOF
}
rungen() {  # rungen <step> <prompts> <unit> [adapter]
  local st=$1 pr=$2 u=$3 lora=${4:-}
  [ -e $G/done/gen.$st ] && return 0
  stop $st
  local cfg; cfg=$(gcfg $st $pr $u $lora) || return 1
  log "UNIT $st start"; ut $st start
  $PY $H/c3/bin/c3_gen.py $cfg >> $G/logs/$st.log 2>&1; local rc=$?
  ut $st end
  local cv; cv=$(covered $pr $G/gens/$u)
  log "UNIT $st end rc=$rc $cv"
  case "$cv" in missing=0\ *) [ $rc -ne 0 ] && log "UNIT $st: complete but exit code $rc (see logs/$st.log)"
                               touch $G/done/gen.$st; return 0 ;; esac
  log "UNIT $st INCOMPLETE"; return 1
}
# 0 prep
if [ ! -e $N2/done/prep ]; then
  stop prep; log "UNIT prep start"
  (cd $N2 && $PY $B/n2_prep.py > $N2/logs/prep.log 2>&1); rc=$?
  log "UNIT prep end rc=$rc"; [ -e $N2/done/prep ] || { log "UNIT prep INCOMPLETE"; exit 1; }
fi
# 1 B6 training (C3 G1's configuration)
U=${S}__B6-train
if [ ! -e $G/done/train.$U ]; then
  stop $U
  [ -e $G/cfg/$U.json ] || $PY - "$BASE" "$G/cfg/$U.json" "$G/adapters/$S" "$P/train_b6.jsonl.gz" <<'EOF'
import json, sys
b, cp, out, train = sys.argv[1:5]
json.dump({'model': b, 'train': train, 'out_dir': out, 'r': 32, 'alpha': 64, 'dropout': 0.05, 'lr': 1e-4, 'epochs': 2,
           'max_seq': 5120, 'batch': 2, 'grad_accum': 8, 'dtype': 'bfloat16', 'seed': 0}, open(cp, 'w'), indent=1)
EOF
  log "UNIT $U start"; ut $U start
  $PY $H/c3/bin/c3_train.py $G/cfg/$U.json >> $G/logs/$U.log 2>&1; rc=$?
  if [ $rc -ne 0 ] && grep -q "OutOfMemoryError\|CUDA out of memory" $G/logs/$U.log; then
    log "UNIT $U: CUDA OOM at batch 2 x 8; retrying at batch 1 x 16 (resumes after the last finished epoch)"
    $PY -c "import json;c=json.load(open('$G/cfg/$U.json'));c.update(batch=1,grad_accum=16);json.dump(c,open('$G/cfg/$U.json','w'),indent=1)"
    $PY $H/c3/bin/c3_train.py $G/cfg/$U.json >> $G/logs/$U.log 2>&1; rc=$?
  fi
  ut $U end; log "UNIT $U end rc=$rc"
  { [ $rc -eq 0 ] && [ -e $G/adapters/$S/done.json ]; } && touch $G/done/train.$U || { log "UNIT $U INCOMPLETE"; exit 1; }
fi
# 2, 3 B6 evaluation in both context modes
for m in curated retrieved; do
  u=${S}__B6__$m
  rungen $u $P/test_$m.jsonl.gz $u $G/adapters/$S || exit 1
  rm -rf $G/merged/$u
  touch $G/done/gen.$u
done
# 4 B0 / B1 in interleaved quarters
for q in 1 2 3 4; do
  for am in B0:curated B1:retrieved; do
    a=${am%%:*}; m=${am##*:}; u=${S}__${a}__$m
    rungen $u.q$q $P/test_${m}_q$q.jsonl.gz $u || exit 1
  done
done
for u in ${S}__B0__curated ${S}__B1__retrieved; do touch $G/done/gen.$u; done
touch $G/done/queue; log "queue done"

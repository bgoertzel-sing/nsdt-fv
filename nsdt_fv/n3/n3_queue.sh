#!/usr/bin/env bash
# N3 order t-2026-12-24-nsdt-fv-n3-forgetting: the GPU queue on the pod (docs/N_PLAN.md sections 4 and 4a). C3's B2
# recipe and code unchanged (c3_train.py: LoRA r 32 / alpha 64 on all layers, lr 1e-4, 2 epochs, no_think, each stage
# from the previous stage's adapter; c3_gen.py: no reasoning, temperature 0.6, top-p 0.95, answer cap ~/c3/cap.json,
# adapter merged per unit), curated context only, 8 samples in every cell.
#   0  frozen base row t = 0 on every stage (one unit, shared by both training seeds; generation seed 0 as C3)
#   seed 1, then seed 2: for t = 1..8: train stage t (training seed 100 s + t), then row t on every stage j <= t + 1
#      (generation seed 100 s + t); prompts ~/n3/prep/rows/row_tNN.jsonl.gz in N2's seeded order
# Every step is skipped when its done marker exists; generation resumes by prompt id, training after the last finished
# epoch. Driver log ~/n3/logs/queue.driver.log; unit logs ~/n3/run/logs; wall minutes ~/n3/run/unit_times.json.
# Stops before the next unit when ~/n3/queue.stop exists. Refuses to start unless ~/n3/prep/guard.json passes.
set -u
H=$HOME; N3=$H/n3; B=$N3/bin; PY=$H/c2/venv/bin/python; R=$N3/run; P=$N3/prep
export HF_HOME=$H/c2/hf MPLBACKEND=Agg TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 VLLM_NO_USAGE_STATS=1
export VLLM_USE_FLASHINFER_SAMPLER=0 C2_REQUIRE_VLLM=1 C1=$H/c1 C0=$H/c0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
BASE=Qwen/Qwen3-1.7B; S=qwen3-1.7b; T=8
CAP=$($PY -c "import json;print(json.load(open('$H/c3/cap.json'))['answer_cap'])") || exit 1
log() { echo "$(date -u +%FT%TZ) $*"; }
stop() { [ -e $N3/queue.stop ] && { log "queue.stop: stopping before $1"; exit 0; }; }
mkdir -p $R/done $R/logs $R/gens $R/cfg $R/adapters $R/merged
[ -e $N3/done/prep ] || { log "prep not done"; exit 1; }
$PY -c "import json,sys;sys.exit(0 if json.load(open('$P/guard.json'))['passes'] is True else 1)" || { log "L1 guard did not pass: not starting"; exit 1; }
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
gcfg() {  # gcfg <unit> <t> <gen seed> [adapter] -> config path
  $PY - "$BASE" "$R" "$1" "$2" "$3" "${4:-}" "$CAP" "$P" <<'EOF'
import json, sys, os
b, R, u, t, seed, lora, cap, P = sys.argv[1:9]
cfg = {'model': b, 'lora': lora or None, 'lora_rank': 64, 'prompts': f'{P}/rows/row_t{int(t):02d}.jsonl.gz',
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
rungen() {  # rungen <unit> <t> <gen seed> [adapter]
  local u=$1 t=$2 sd=$3 lora=${4:-}
  [ -e $R/done/gen.$u ] && return 0
  stop $u
  local cfg; cfg=$(gcfg $u $t $sd $lora) || return 1
  log "UNIT $u start"; ut $u start
  $PY $H/c3/bin/c3_gen.py $cfg >> $R/logs/$u.log 2>&1; local rc=$?
  ut $u end
  local cv; cv=$(count $P/rows/row_t$(printf %02d $t).jsonl.gz $R/gens/$u)
  log "UNIT $u end rc=$rc $cv"
  case "$cv" in missing=0\ *) [ $rc -ne 0 ] && log "UNIT $u: complete but exit code $rc (see logs/$u.log)"
                               rm -rf $R/merged/$u; touch $R/done/gen.$u; return 0 ;; esac
  log "UNIT $u INCOMPLETE"; return 1
}
trainunit() {  # trainunit <unit> <cfg> <out dir>
  local u=$1 cfg=$2 out=$3
  [ -e $R/done/train.$u ] && return 0
  stop $u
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

# 0 frozen base row
rungen ${S}__base__s00 0 0 || exit 1
# B2, two training seeds, stage by stage
for s in 1 2; do
  for t in $(seq 1 $T); do
    tt=$(printf %02d $t); pt=$(printf %02d $((t-1)))
    U=${S}__B2-seed${s}__s${tt}__train; out=$R/adapters/seed$s/s$tt
    init=""; [ $t -gt 1 ] && init=$R/adapters/seed$s/s$pt
    $PY - "$BASE" "$R/cfg/$U.json" "$out" "$P/train_s$tt.jsonl.gz" "$init" "$((100 * s + t))" <<'EOF'
import json, os, sys
b, cp, out, train, init, seed = sys.argv[1:7]
cfg = {'model': b, 'train': train, 'out_dir': out, 'init_adapter': init or None, 'no_think': True, 'r': 32, 'alpha': 64,
       'layers_top_fraction': None, 'dropout': 0.05, 'lr': 1e-4, 'epochs': 2, 'max_seq': 5120, 'batch': 2,
       'grad_accum': 8, 'dtype': 'bfloat16', 'seed': int(seed)}
if os.path.exists(cp):          # keep a batch change made after an OOM
    old = json.load(open(cp)); cfg.update(batch=old.get('batch', 2), grad_accum=old.get('grad_accum', 8))
json.dump(cfg, open(cp, 'w'), indent=1)
EOF
    trainunit $U $R/cfg/$U.json $out || exit 1
    rungen ${S}__B2-seed${s}__s$tt $t $((100 * s + t)) $out || exit 1
  done
  touch $R/done/seed$s; log "seed $s done"
done
touch $R/done/queue; log "queue done"

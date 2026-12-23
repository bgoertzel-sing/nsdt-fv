#!/usr/bin/env bash
# C3 order t-2026-12-20-nsdt-fv-c3: the GPU queue on the pod. Every step is skipped when its done marker exists;
# generation resumes by prompt id (c3_gen.py), training after the last finished epoch (c3_train.py).
#   phase G1 (root ~/c3/g1, C2b): Qwen3-1.7B B0 curated and B1 retrieved on C2's 160 sample, B6 training on every
#     L1-clean wake obligation (~/c3/prep/train_b6.jsonl.gz), B6 curated and retrieved; reasoning 2,048 tokens with
#     budget forcing (as C2's scoped run), answer cap from ~/c3/cap.json. Then it waits (<= 3 h) for the four units'
#     checks and writes the G1 report (c2_units.py report with C2=~/c3/g1).
#   phase C3 (root ~/c3/run): frozen base (s00), then B2 (LoRA r32 on all layers) and B2c (cap: rank-64 LoRA on the top
#     third of the layers) stage by stage over the 8 stages: train on the stage's kept wake set from the previous
#     stage's adapter, then evaluate (no reasoning, answer cap) on the evaluation subset per c3_lib.eval_requests.
# Driver log: ~/c3/logs/queue.driver.log; per-unit logs in <root>/logs; wall minutes in <root>/unit_times.json.
# Stops before the next unit when ~/c3/queue.stop exists.
set -u
H=$HOME; C3=$H/c3; B=$C3/bin; PY=$H/c2/venv/bin/python; G=$C3/g1; R=$C3/run
export HF_HOME=$H/c2/hf MPLBACKEND=Agg TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 VLLM_NO_USAGE_STATS=1
export VLLM_USE_FLASHINFER_SAMPLER=0 C2_REQUIRE_VLLM=1 C1=$H/c1 C0=$H/c0
# weights from C2's cache, no Hub calls (the Hub answered 429 during the cap check)
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
BASE=Qwen/Qwen3-1.7B; S=qwen3-1.7b
CAP=$($PY -c "import json;print(json.load(open('$C3/cap.json'))['answer_cap'])") || exit 1
log() { echo "$(date -u +%FT%TZ) $*"; }
stop() { [ -e $C3/queue.stop ] && { log "queue.stop: stopping before $1"; exit 0; }; }
ut() {  # ut <root> <unit> <start|end>
  $PY - "$1" "$2" "$3" <<'EOF'
import json, sys, time, os
root, u, ev = sys.argv[1:4]
p = os.path.join(root, 'unit_times.json'); d = json.load(open(p)) if os.path.exists(p) else {}
r = d.setdefault(u, {'minutes': 0.0, 'sessions': 0})
if ev == 'start': r['open'] = time.time(); r['sessions'] += 1
elif r.get('open'): r['minutes'] = round(r['minutes'] + (time.time() - r.pop('open')) / 60, 2)
json.dump(d, open(p + '.tmp', 'w'), indent=1); os.replace(p + '.tmp', p)
EOF
}
count() {  # count <gens dir> -> "<distinct ids> <samples>"
  $PY - "$1" <<'EOF'
import gzip, json, sys, glob
ids = set(); k = 0
for f in glob.glob(sys.argv[1] + '/chunk_*.jsonl.gz'):
    for l in gzip.open(f, 'rt'):
        ids.add(json.loads(l)['id']); k += 1
print(len(ids), k)
EOF
}
expect() {  # expect <prompts.jsonl.gz> <default n> -> "<ids> <samples>"
  $PY - "$1" "$2" <<'EOF'
import gzip, json, sys
r = [json.loads(l) for l in gzip.open(sys.argv[1], 'rt')]
print(len({x['id'] for x in r}), sum(x.get('n', int(sys.argv[2])) for x in r))
EOF
}
rungen() {  # rungen <root> <unit> <cfg>   (cfg written; prompts in cfg)
  local root=$1 u=$2 cfg=$3
  [ -e $root/done/gen.$u ] && return 0
  stop $u
  local want; want=$(expect "$($PY -c "import json;print(json.load(open('$cfg'))['prompts'])")" 8)
  log "UNIT $u start"; ut $root $u start
  $PY $B/c3_gen.py $cfg >> $root/logs/$u.log 2>&1; local rc=$?
  ut $root $u end
  local md; md=$($PY -c "import json;print(json.load(open('$cfg')).get('merge_dir') or '')")
  local got; got=$(count $root/gens/$u)
  log "UNIT $u end rc=$rc ids,samples=$got want=$want"
  if [ "$got" = "$want" ]; then
    [ $rc -ne 0 ] && log "UNIT $u: generation complete but exit code $rc (ignored, see logs/$u.log)"
    touch $root/done/gen.$u; return 0
  fi
  log "UNIT $u INCOMPLETE"; return 1
}
trainunit() {  # trainunit <root> <unit> <cfg> <out dir>
  local root=$1 u=$2 cfg=$3 out=$4
  [ -e $root/done/train.$u ] && return 0
  stop $u
  log "UNIT $u start"; ut $root $u start
  $PY $B/c3_train.py $cfg >> $root/logs/$u.log 2>&1; local rc=$?
  if [ $rc -ne 0 ] && grep -q "OutOfMemoryError\|CUDA out of memory" $root/logs/$u.log; then
    log "UNIT $u: CUDA OOM at batch 2 x 8; retrying at batch 1 x 16 (resumes after the last finished epoch)"
    $PY -c "import json;c=json.load(open('$cfg'));c.update(batch=1,grad_accum=16);json.dump(c,open('$cfg','w'),indent=1)"
    $PY $B/c3_train.py $cfg >> $root/logs/$u.log 2>&1; rc=$?
  fi
  ut $root $u end; log "UNIT $u end rc=$rc"
  if [ $rc -eq 0 ] && [ -e $out/done.json ]; then touch $root/done/train.$u; return 0; fi
  log "UNIT $u INCOMPLETE"; return 1
}

# ------------------------------------------------------------------ phase G1 (C2b)
mkdir -p $G/done $G/logs $G/gens $G/cfg $G/adapters $G/prep $G/check $G/commit
for f in test_sets.json test_curated.jsonl.gz test_retrieved.jsonl.gz prompt_stats.json prompt_hashes.json; do
  [ -e $G/prep/$f ] || ln -s $H/c2s/prep/$f $G/prep/$f
done
[ -e $G/prep/guard.json ] || ln -s $C3/prep/guard.json $G/prep/guard.json
[ -e $G/env.json ] || ln -s $H/c2/env.json $G/env.json
[ -e $G/check/gt ] || ln -s $H/c2/check/gt $G/check/gt
[ -e $G/budget.json ] || echo "{\"think_budget\": 2048, \"answer_budget\": $CAP, \"chunk\": 32, \"max_num_seqs\": 128}" > $G/budget.json
gcfg() {  # gcfg <arm> <mode> [adapter]
  local arm=$1 mode=$2 lora=${3:-}; local u=${S}__${arm}__${mode}
  $PY - "$BASE" "$G/cfg/$u.json" "$mode" "$u" "$G" "$lora" <<'EOF'
import json, sys, os
b, cp, mode, u, G, lora = sys.argv[1:7]
bud = json.load(open(f'{G}/budget.json'))
cfg = {'model': b, 'lora': lora or None, 'lora_rank': 32, 'prompts': f'{G}/prep/test_{mode}.jsonl.gz',
       'out_dir': f'{G}/gens/{u}', 'n': 8, 'temperature': 0.6, 'top_p': 0.95, 'max_tokens': None,
       'think_budget': bud['think_budget'], 'answer_budget': bud['answer_budget'],
       'max_prompt_tokens': 4096, 'gpu_mem_util': 0.90, 'max_num_seqs': bud['max_num_seqs'],
       'dtype': 'bfloat16', 'chunk': bud['chunk'], 'seed': 0, 'raw_every': 16, 'lib_dir': os.path.dirname(sys.argv[0]) or f"{os.path.expanduser('~')}/c3/bin"}
cfg['lib_dir'] = os.path.expanduser('~/c3/bin')
if lora:
    cfg['merge_dir'] = f'{G}/merged/{os.path.basename(lora.rstrip("/"))}__{mode}'
json.dump(cfg, open(cp, 'w'), indent=1)
EOF
  echo $G/cfg/$u.json
}
rungen $G ${S}__B0__curated $(gcfg B0 curated) || exit 1
rungen $G ${S}__B1__retrieved $(gcfg B1 retrieved) || exit 1
U=${S}__B6-train
$PY - "$BASE" "$G/cfg/$U.json" "$G/adapters/$S" "$C3/prep/train_b6.jsonl.gz" <<'EOF'
import json, sys
b, cp, out, train = sys.argv[1:5]
json.dump({'model': b, 'train': train, 'out_dir': out, 'r': 32, 'alpha': 64, 'dropout': 0.05, 'lr': 1e-4, 'epochs': 2,
           'max_seq': 5120, 'batch': 2, 'grad_accum': 8, 'dtype': 'bfloat16', 'seed': 0}, open(cp, 'w'), indent=1)
EOF
[ -e $G/done/train.$U ] || trainunit $G $U $G/cfg/$U.json $G/adapters/$S || exit 1
for m in curated retrieved; do
  u=${S}__B6__$m
  rungen $G $u $(gcfg B6 $m $G/adapters/$S) || exit 1
  rm -rf $G/merged/${S}__$m
done
touch $G/done/queue
if [ ! -e $G/done/report ]; then
  for i in $(seq 1 180); do
    n=0; for u in ${S}__B0__curated ${S}__B1__retrieved ${S}__B6__curated ${S}__B6__retrieved; do [ -e $G/done/check.$u ] && n=$((n+1)); done
    [ $n -ge 4 ] && break; sleep 60
  done
  C2=$G C2_BASES=$BASE $PY $B/c2_units.py report --final > $G/logs/report.log 2>&1 && touch $G/done/report
  log "G1 report written rc=$? checks_done=$n/4"
fi

# ------------------------------------------------------------------ phase C3
mkdir -p $R/done $R/logs $R/gens $R/cfg $R/adapters $R/prep $R/check $R/commit
for f in eval_sets.json test_curated.jsonl.gz test_retrieved.jsonl.gz gt_jobs.jsonl guard.json pool.json; do
  [ -e $R/prep/$f ] || ln -s $C3/prep/$f $R/prep/$f
done
ecfg() {  # ecfg <unit> <t> <mode> [adapter]  -> prompts (c3_lib.eval_requests) and config
  $PY - "$BASE" "$R" "$1" "$2" "$3" "${4:-}" "$CAP" <<'EOF'
import gzip, json, sys, os
sys.path.insert(0, os.path.expanduser('~/c3/bin'))
import c3_lib as L3
b, R, u, t, mode, lora, cap = sys.argv[1:8]
t, cap = int(t), int(cap)
es = json.load(open(f'{R}/prep/eval_sets.json'))
tbi = {i: es['test_by_stage'][s] for i, s in enumerate(es['stages'], 1)}
reqs = L3.eval_requests(t, tbi, 8, 4)
P = {}
for l in gzip.open(f'{R}/prep/test_{mode}.jsonl.gz', 'rt'):
    r = json.loads(l); P[r['id']] = r
pf = f'{R}/cfg/{u}_prompts.jsonl.gz'
with gzip.open(pf, 'wt') as f:
    for j, oid, n in reqs:
        p = P[oid]
        f.write(json.dumps({'id': oid, 'thm_name': p['thm_name'], 'messages': p['messages'], 'n': n, 'stage': j}) + '\n')
cfg = {'model': b, 'lora': lora or None, 'lora_rank': 64, 'prompts': pf, 'out_dir': f'{R}/gens/{u}', 'n': 8,
       'temperature': 0.6, 'top_p': 0.95, 'max_tokens': cap, 'max_prompt_tokens': 4096, 'gpu_mem_util': 0.90,
       'max_num_seqs': 128, 'dtype': 'bfloat16', 'chunk': 64, 'seed': t, 'raw_every': 64,
       'lib_dir': os.path.expanduser('~/c3/bin'), 'enable_thinking': False, 'enforce_eager': True}
if lora:
    cfg['merge_dir'] = f'{R}/merged/{u}'
json.dump(cfg, open(f'{R}/cfg/{u}.json', 'w'), indent=1)
print(f'{R}/cfg/{u}.json')
EOF
}
for m in curated retrieved; do
  u=${S}__base__s00__$m
  [ -e $R/done/gen.$u ] || rungen $R $u $(ecfg $u 0 $m) || exit 1
done
for arm in B2 B2c; do
  for t in 1 2 3 4 5 6 7 8; do
    tt=$(printf %02d $t); pt=$(printf %02d $((t-1)))
    U=${S}__${arm}__s${tt}__train; out=$R/adapters/$S/$arm/s$tt
    init=""; [ $t -gt 1 ] && init=$R/adapters/$S/$arm/s$pt
    $PY - "$BASE" "$R/cfg/$U.json" "$out" "$C3/prep/train_s$tt.jsonl.gz" "$init" "$arm" "$t" <<'EOF'
import json, sys
b, cp, out, train, init, arm, t = sys.argv[1:8]
cfg = {'model': b, 'train': train, 'out_dir': out, 'init_adapter': init or None, 'no_think': True,
       'r': 32 if arm == 'B2' else 64, 'alpha': 64 if arm == 'B2' else 128,
       'layers_top_fraction': None if arm == 'B2' else 1 / 3, 'dropout': 0.05, 'lr': 1e-4, 'epochs': 2,
       'max_seq': 5120, 'batch': 2, 'grad_accum': 8, 'dtype': 'bfloat16', 'seed': int(t)}
import os
if os.path.exists(cp):          # keep a batch change made after an OOM
    old = json.load(open(cp)); cfg.update(batch=old.get('batch', 2), grad_accum=old.get('grad_accum', 8))
json.dump(cfg, open(cp, 'w'), indent=1)
EOF
    trainunit $R $U $R/cfg/$U.json $out || exit 1
    for m in curated retrieved; do
      u=${S}__${arm}__s${tt}__$m
      [ -e $R/done/gen.$u ] && continue
      rungen $R $u $(ecfg $u $t $m $out) || exit 1
      rm -rf $R/merged/$u
    done
  done
done
touch $R/done/queue; log "queue done"

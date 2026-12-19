#!/usr/bin/env bash
# C2 re-scoped GPU queue (cos note, 2026-12-19): the frozen arms of every base on the stratified 160-obligation sample
# (~/c2s, built by c2_scope.py), with a per-sample token budget (c2_gen.py think_budget/answer_budget). Order: B0 curated
# for the three bases, then B1 retrieved for the three bases, so a stop at the deadline leaves whole comparable rows.
# Same sampling as the full queue otherwise (n 8, temperature 0.6, top-p 0.95, prompts fitted to 4,096 tokens).
# Budget from ~/c2s/budget.json ({"think_budget": .., "answer_budget": ..}). Stops at ~/c2s/queue.stop.
set -u
C2=$HOME/c2; S=${C2S:-$HOME/c2s}; B=$C2/bin; PY=$C2/venv/bin/python
export HF_HOME=$C2/hf MPLBACKEND=Agg TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 VLLM_NO_USAGE_STATS=1
export VLLM_USE_FLASHINFER_SAMPLER=0 C2_REQUIRE_VLLM=1
mkdir -p $S/done $S/logs $S/gens $S/cfg
cd $S
BASES=${C2S_BASES:-"AI-MO/Kimina-Prover-RL-1.7B AI-MO/Kimina-Prover-RL-0.6B Qwen/Qwen3-1.7B"}
short() { basename "$1" | tr 'A-Z' 'a-z'; }
log() { echo "$(date -u +%FT%TZ) $*"; }
NT=$($PY -c "import json;print(json.load(open('$S/prep/test_sets.json'))['n_test'])")
gen() {  # gen <base> <arm> <mode>
  local b=$1 arm=$2 mode=$3; local s=$(short $b); local u=${s}__${arm}__${mode}
  [ -e $S/done/gen.$u ] && return 0
  [ -e $S/queue.stop ] && { log "queue.stop: not starting $u"; exit 0; }
  $PY - "$b" "$S/cfg/$u.json" "$mode" "$u" "$S" <<'EOF'
import json, sys, os
b, cp, mode, u, S = sys.argv[1:6]
bud = json.load(open(f'{S}/budget.json'))
cfg = {'model': b, 'lora': None, 'lora_rank': 32, 'prompts': f'{S}/prep/test_{mode}.jsonl.gz',
       'out_dir': f'{S}/gens/{u}', 'n': 8, 'temperature': 0.6, 'top_p': 0.95, 'max_tokens': None,
       'think_budget': bud['think_budget'], 'answer_budget': bud['answer_budget'],
       'max_prompt_tokens': 4096, 'gpu_mem_util': 0.90, 'max_num_seqs': bud.get('max_num_seqs', 128),
       'dtype': 'bfloat16', 'chunk': bud.get('chunk', 32), 'seed': 0, 'raw_every': 16,
       'lib_dir': os.path.expanduser('~/c2/bin')}
json.dump(cfg, open(cp, 'w'), indent=1)
EOF
  log "UNIT $u start $(date +%s)"
  $PY $B/c2_gen.py $S/cfg/$u.json >> $S/logs/$u.log 2>&1; rc=$?
  n=$($PY - "$S/gens/$u" <<'EOF'
import gzip, json, sys, glob
ids = set(); k = 0
for f in glob.glob(sys.argv[1] + '/chunk_*.jsonl.gz'):
    for l in gzip.open(f, 'rt'):
        ids.add(json.loads(l)['id']); k += 1
print(len(ids), k)
EOF
)
  log "UNIT $u end $(date +%s) rc=$rc prompts,samples=$n"
  if [ $rc -eq 0 ] && [ "$n" = "$NT $((NT * 8))" ]; then touch $S/done/gen.$u; else log "UNIT $u INCOMPLETE"; return 1; fi
}
for b in $BASES; do gen $b B0 curated || exit 1; done
for b in $BASES; do gen $b B1 retrieved || exit 1; done
touch $S/done/queue; log "queue done"

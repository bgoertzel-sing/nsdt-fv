#!/usr/bin/env bash
# Order t-2026-12-26-nsdt-fv-g1-seed-fix (docs/N_PLAN.md 2c): regenerate N2's B6 units with the fixed c3_gen.py
# (recorded per-item/attempt second-request seed, repeat guard). Everything else is n2_queue.sh's gcfg/rungen:
# N2's adapter, prompts, config (seed 0, T 0.6, top-p 0.95, think 2048, answer cap from ~/c3/cap.json, n 8, chunk 32).
# Own folder ~/g1fix (N2's ~/n2 is read only). Steps: pilot (16 curated prompts, separate dir, not used in results),
# B6 curated, B6 retrieved. Resumable (done markers; generation resumes by prompt id). Stops at ~/g1fix/queue.stop.
set -u
H=$HOME; N2=$H/n2; G=$H/g1fix; PY=$H/c2/venv/bin/python; P=$N2/prep; AD=$N2/g1/adapters/qwen3-1.7b
export HF_HOME=$H/c2/hf MPLBACKEND=Agg TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 VLLM_NO_USAGE_STATS=1
export VLLM_USE_FLASHINFER_SAMPLER=0 C2_REQUIRE_VLLM=1 C1=$H/c1 C0=$H/c0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
BASE=Qwen/Qwen3-1.7B; S=qwen3-1.7b
CAP=$($PY -c "import json;print(json.load(open('$H/c3/cap.json'))['answer_cap'])") || exit 1
log() { echo "$(date -u +%FT%TZ) $*"; }
stop() { [ -e $G/queue.stop ] && { log "queue.stop: stopping before $1"; exit 0; }; }
mkdir -p $G/done $G/logs $G/gens $G/cfg $G/pilot
ut() {
  $PY - "$G" "$1" "$2" <<'PYEOF'
import json, sys, time, os
root, u, ev = sys.argv[1:4]
p = os.path.join(root, 'unit_times.json'); d = json.load(open(p)) if os.path.exists(p) else {}
r = d.setdefault(u, {'minutes': 0.0, 'sessions': 0})
if ev == 'start': r['open'] = time.time(); r['sessions'] += 1
elif r.get('open'): r['minutes'] = round(r['minutes'] + (time.time() - r.pop('open')) / 60, 2)
json.dump(d, open(p + '.tmp', 'w'), indent=1); os.replace(p + '.tmp', p)
PYEOF
}
covered() {
  $PY - "$1" "$2" <<'PYEOF'
import gzip, json, sys, glob
from collections import Counter
want = [json.loads(l)['id'] for l in gzip.open(sys.argv[1], 'rt')]
c = Counter()
for f in glob.glob(sys.argv[2] + '/chunk_*.jsonl.gz'):
    for l in gzip.open(f, 'rt'):
        c[json.loads(l)['id']] += 1
print(f"missing={sum(1 for i in want if c[i] < 8)} of {len(want)}")
PYEOF
}
gcfg() {  # gcfg <cfg name> <prompts> <out dir> <merge dir>   (n2_queue.sh gcfg; only out_dir/merge_dir differ)
  $PY - "$BASE" "$G/cfg/$1.json" "$2" "$3" "$CAP" "$AD" "$4" <<'PYEOF'
import json, sys, os
b, cp, prompts, out, cap, lora, merge = sys.argv[1:8]
cfg = {'model': b, 'lora': lora, 'lora_rank': 32, 'prompts': prompts, 'out_dir': out, 'n': 8,
       'temperature': 0.6, 'top_p': 0.95, 'max_tokens': None, 'think_budget': 2048, 'answer_budget': int(cap),
       'max_prompt_tokens': 4096, 'gpu_mem_util': 0.90, 'max_num_seqs': 128, 'dtype': 'bfloat16', 'chunk': 32,
       'seed': 0, 'raw_every': 16, 'lib_dir': os.path.expanduser('~/c3/bin'), 'merge_dir': merge}
json.dump(cfg, open(cp, 'w'), indent=1)
print(cp)
PYEOF
}
rungen() {  # rungen <unit> <prompts> <out dir>
  local u=$1 pr=$2 out=$3
  [ -e $G/done/gen.$u ] && return 0
  stop $u
  local cfg; cfg=$(gcfg $u $pr $out $G/merged/$u) || return 1
  log "UNIT $u start"; ut $u start
  $PY $G/bin/c3_gen.py $cfg >> $G/logs/$u.log 2>&1; local rc=$?
  ut $u end
  local cv; cv=$(covered $pr $out)
  log "UNIT $u end rc=$rc $cv"
  [ $rc -eq 5 ] && { log "UNIT $u REPEAT GUARD stopped the run"; exit 5; }
  case "$cv" in missing=0\ *) [ $rc -eq 0 ] && { touch $G/done/gen.$u; return 0; } ;; esac
  log "UNIT $u INCOMPLETE"; return 1
}
# pilot: the first 16 prompts of the curated file, own directory, discarded from results
[ -e $G/pilot/prompts.jsonl.gz ] || $PY -c "
import gzip; L=gzip.open('$P/test_curated.jsonl.gz','rt').readlines()[:16]; gzip.open('$G/pilot/prompts.jsonl.gz','wt').writelines(L)"
rungen pilot $G/pilot/prompts.jsonl.gz $G/pilot/gens || exit 1
rm -rf $G/merged/pilot
for m in curated retrieved; do
  u=${S}__B6__$m
  rungen $u $P/test_$m.jsonl.gz $G/gens/$u || exit 1
  rm -rf $G/merged/$u   # as n2_queue.sh: the adapter is merged per mode and the merged model deleted after it
done
touch $G/done/queue; log "queue done"

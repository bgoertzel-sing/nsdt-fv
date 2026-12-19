#!/usr/bin/env bash
# C2 GPU queue on the pod (pod port of the notebook's "units" cell). One GPU unit at a time, in this order:
#   prep (prompts, embeddings, L1 guard) -> model downloads (+ base weight hashes) ->
#   B0 curated and B1 retrieved for Kimina-Prover-RL-1.7B, Kimina-Prover-RL-0.6B, Qwen3-1.7B ->
#   (wait for the frozen arms' checks) -> best base first: B6 training, B6 curated, B6 retrieved -> next base.
# Every step is skipped when its done marker exists; generation resumes by prompt id, training after the last epoch.
# Driver log: ~/c2/logs/c2_queue.driver.log; per-unit logs ~/c2/logs/<unit>.log; wall minutes in ~/c2/unit_times.json.
set -u
C2=$HOME/c2; B=$C2/bin; PY=$C2/venv/bin/python
export HF_HOME=$C2/hf MPLBACKEND=Agg TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 VLLM_NO_USAGE_STATS=1
# FlashInfer's sampling kernel is compiled at start-up and needs curand.h, which the pod's CUDA 12.6 toolkit does not
# match (torch is cu13.0): first attempt failed with 'curand.h: No such file or directory'. vLLM's own sampler instead.
export VLLM_USE_FLASHINFER_SAMPLER=0 C2_REQUIRE_VLLM=1
mkdir -p $C2/done $C2/logs $C2/gens $C2/adapters $C2/cfg
cd $C2
BASES="AI-MO/Kimina-Prover-RL-1.7B AI-MO/Kimina-Prover-RL-0.6B Qwen/Qwen3-1.7B"
short() { basename "$1" | tr 'A-Z' 'a-z'; }
log() { echo "$(date -u +%FT%TZ) $*"; }
ut() {  # ut <unit> <start|end>: accumulate wall minutes per GPU unit (resumed units add up)
  $PY - "$1" "$2" <<'EOF'
import json, sys, time, os
p = os.path.expanduser('~/c2/unit_times.json'); d = json.load(open(p)) if os.path.exists(p) else {}
u, ev = sys.argv[1], sys.argv[2]; r = d.setdefault(u, {'minutes': 0.0, 'sessions': 0})
if ev == 'start': r['open'] = time.time(); r['sessions'] += 1
elif r.get('open'): r['minutes'] = round(r['minutes'] + (time.time() - r.pop('open')) / 60, 2)
json.dump(d, open(p + '.tmp', 'w'), indent=1); os.replace(p + '.tmp', p)
EOF
}
[ -e $C2/done/install ] || { log "install not done"; exit 1; }
if [ ! -e $C2/done/env ]; then
  $PY - > $C2/env.json <<'EOF'
import json, platform, subprocess, torch, vllm, transformers, peft, os
g = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total,driver_version', '--format=csv,noheader'], capture_output=True, text=True).stdout.strip()
print(json.dumps({'gpu': g, 'torch': torch.__version__, 'cuda': torch.version.cuda, 'vllm': vllm.__version__,
                  'transformers': transformers.__version__, 'peft': peft.__version__, 'python': platform.python_version(),
                  'backend': 'vllm', 'cpu_quota': open('/sys/fs/cgroup/cpu.max').read().split(),
                  'mem_max_gib': int(open('/sys/fs/cgroup/memory.max').read()) / 2**30}))
EOF
  touch $C2/done/env
fi
if [ ! -e $C2/done/prep ]; then
  log "prep start"; ut prep start
  $PY $B/c2_prep.py --embed-python $PY >> $C2/logs/prep.log 2>&1 || { ut prep end; log "prep FAILED"; exit 1; }
  ut prep end; log "prep done"
fi
for b in $BASES; do
  s=$(short $b)
  if [ ! -e $C2/done/dl.$s ]; then
    $PY -c "from huggingface_hub import snapshot_download; print(snapshot_download('$b'))" > $C2/cfg/path.$s 2>> $C2/logs/download.log \
      || { log "download $b FAILED"; exit 1; }
    (cd "$(cat $C2/cfg/path.$s)" && sha256sum $(find -L . -name '*.safetensors' | sort)) > $C2/base_hash.$s.start
    touch $C2/done/dl.$s; log "downloaded $b"
  fi
done
gen() {  # gen <base> <arm> <mode> [lora]
  local b=$1 arm=$2 mode=$3 lora=${4:-}; local s=$(short $b); local u=${s}__${arm}__${mode}
  [ -e $C2/done/gen.$u ] && return 0
  $PY - "$b" "$C2/cfg/$u.json" "$mode" "$u" "$lora" <<'EOF'
import json, sys, os
b, cp, mode, u, lora = sys.argv[1:6]
C2 = os.path.expanduser('~/c2')
cfg = {'model': b, 'lora': lora or None, 'lora_rank': 32, 'prompts': f'{C2}/prep/test_{mode}.jsonl.gz',
       'out_dir': f'{C2}/gens/{u}', 'n': 8, 'temperature': 0.6, 'top_p': 0.95, 'max_tokens': 8192,
       'max_prompt_tokens': 4096, 'gpu_mem_util': 0.90, 'max_num_seqs': 96, 'dtype': 'bfloat16', 'chunk': 64,
       'seed': 0, 'raw_every': 16, 'lib_dir': f'{C2}/bin'}
json.dump(cfg, open(cp, 'w'), indent=1)
EOF
  log "UNIT $u start"; ut $u start
  $PY $B/c2_gen.py $C2/cfg/$u.json >> $C2/logs/$u.log 2>&1; rc=$?
  ut $u end
  n=$($PY - "$u" <<'EOF'
import gzip, json, sys, os, glob
u = sys.argv[1]; ids = set(); k = 0
for f in glob.glob(os.path.expanduser(f'~/c2/gens/{u}/chunk_*.jsonl.gz')):
    for l in gzip.open(f, 'rt'):
        r = json.loads(l); ids.add(r['id']); k += 1
print(len(ids), k)
EOF
)
  log "UNIT $u end rc=$rc prompts,samples=$n"
  if [ $rc -eq 0 ] && [ "$n" = "523 4184" ]; then touch $C2/done/gen.$u; else log "UNIT $u INCOMPLETE"; return 1; fi
}
for b in $BASES; do
  gen $b B0 curated || exit 1
  gen $b B1 retrieved || exit 1
done
# B6: wait (at most 4 h) for the checks of the six frozen units, then order the bases best first
for i in $(seq 1 240); do
  n=$(ls $C2/done/ | grep -c '^check\..*__B[01]__'); [ "$n" -ge 6 ] && break; sleep 60
done
order=$($PY $B/c2_units.py best); log "B6 order: $order"
for b in $order; do
  s=$(short $b); u=${s}__B6-train
  if [ ! -e $C2/done/train.$s ]; then
    $PY - "$b" "$C2/cfg/$u.json" "$s" <<'EOF'
import json, sys, os
b, cp, s = sys.argv[1:4]
C2 = os.path.expanduser('~/c2')
json.dump({'model': b, 'train': f'{C2}/prep/train.jsonl.gz', 'out_dir': f'{C2}/adapters/{s}', 'r': 32, 'alpha': 64,
           'dropout': 0.05, 'lr': 1e-4, 'epochs': 2, 'max_seq': 5120, 'batch': 2, 'grad_accum': 8,
           'dtype': 'bfloat16', 'seed': 0}, open(cp, 'w'), indent=1)
EOF
    log "UNIT $u start"; ut $u start
    $PY $B/c2_train.py $C2/cfg/$u.json >> $C2/logs/$u.log 2>&1; rc=$?
    ut $u end; log "UNIT $u end rc=$rc"
    [ $rc -eq 0 ] && [ -e $C2/adapters/$s/done.json ] && touch $C2/done/train.$s || { log "UNIT $u INCOMPLETE"; exit 1; }
  fi
  gen $b B6 curated $C2/adapters/$s || exit 1
  gen $b B6 retrieved $C2/adapters/$s || exit 1
done
for b in $BASES; do
  s=$(short $b); (cd "$(cat $C2/cfg/path.$s)" && sha256sum $(find -L . -name '*.safetensors' | sort)) > $C2/base_hash.$s.end
done
touch $C2/done/queue; log "queue done"

#!/usr/bin/env bash
# C3 order step 1 (answer cap): the answer-length distribution on 16 prompts before any long run.
# 16 prompts = 2 per stage, seeded (seed 0), from C2's 160-obligation sample (curated prompts), Qwen3-1.7B frozen,
# 8 samples each (temperature 0.6, top-p 0.95, prompts fitted to 4,096 tokens), in the two forms the order's arms use:
#   think  : C2b B0/B1/B6 form, 2,048 reasoning tokens with budget forcing, then at most CAP answer tokens
#   nothink: C3 form (notebook: no reasoning at evaluation), at most CAP tokens
# Usage: c3_capcheck.sh <cap> ; results in ~/c3/capcheck/<form>_<cap>/ and summary.<form>_<cap>.json
set -u
CAP=$1
C3=$HOME/c3; B=$C3/bin; PY=$HOME/c2/venv/bin/python
export HF_HOME=$HOME/c2/hf MPLBACKEND=Agg TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1 VLLM_NO_USAGE_STATS=1
export VLLM_USE_FLASHINFER_SAMPLER=0 C2_REQUIRE_VLLM=1
# the weights are in C2's cache; offline mode avoids the Hub's 429 rate limit (first 6,144 attempt failed on it)
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
mkdir -p $C3/capcheck && cd $C3/capcheck
$PY - <<'EOF'
import gzip, json, random, os
H = os.path.expanduser('~')
ts = json.load(open(f'{H}/c2s/prep/test_sets.json'))
rng = random.Random(0)
pick = set()
for s in ts['stages']:
    pick |= set(rng.sample(sorted(ts['test_by_stage'][s]), 2))
lines = [l for l in gzip.open(f'{H}/c2s/prep/test_curated.jsonl.gz', 'rt') if json.loads(l)['id'] in pick]
assert len(lines) == 16
with gzip.open('prompts16.jsonl.gz', 'wt') as f:
    f.write(''.join(lines))
json.dump(sorted(pick), open('prompts16_ids.json', 'w'), indent=1)
EOF
for form in think nothink; do
  u=${form}_$CAP
  $PY - "$form" "$CAP" "$u" <<'EOF'
import json, sys, os
form, cap, u = sys.argv[1], int(sys.argv[2]), sys.argv[3]
H = os.path.expanduser('~')
cfg = {'model': 'Qwen/Qwen3-1.7B', 'lora': None, 'prompts': f'{H}/c3/capcheck/prompts16.jsonl.gz',
       'out_dir': f'{H}/c3/capcheck/{u}', 'n': 8, 'temperature': 0.6, 'top_p': 0.95, 'max_prompt_tokens': 4096,
       'gpu_mem_util': 0.90, 'max_num_seqs': 128, 'dtype': 'bfloat16', 'chunk': 16, 'seed': 0, 'raw_every': 4,
       'lib_dir': f'{H}/c3/bin'}
if form == 'think':
    cfg.update(max_tokens=None, think_budget=2048, answer_budget=cap)
else:
    cfg.update(max_tokens=cap, enable_thinking=False, enforce_eager=True)
json.dump(cfg, open(f'{H}/c3/capcheck/{u}.json', 'w'), indent=1)
EOF
  [ -e $u/chunk_00000.jsonl.gz ] || $PY $B/c3_gen.py $u.json > $u.log 2>&1
  $PY - "$u" <<'EOF'
import gzip, json, sys, glob
u = sys.argv[1]
r = [json.loads(l) for f in sorted(glob.glob(f'{u}/chunk_*.jsonl.gz')) for l in gzip.open(f, 'rt')]
ans = sorted(x.get('answer_tokens', x['n_tokens']) for x in r)
cut = sum(x['finish'] == 'length' for x in r)
q = lambda p: ans[min(len(ans) - 1, int(p * len(ans)))]
out = {'unit': u, 'samples': len(r), 'prompts': len({x['id'] for x in r}), 'answer_cut': cut,
       'answer_cut_share': round(cut / len(r), 4), 'forced': sum(bool(x.get('forced')) for x in r),
       'answer_tokens_p50': q(.5), 'answer_tokens_p90': q(.9), 'answer_tokens_max': ans[-1],
       'candidates': sum(bool(x['cand']) for x in r), 'extract': {}}
for x in r:
    out['extract'][x['extract']] = out['extract'].get(x['extract'], 0) + 1
json.dump(out, open(f'summary.{u}.json', 'w'), indent=1)
print(json.dumps(out))
EOF
done

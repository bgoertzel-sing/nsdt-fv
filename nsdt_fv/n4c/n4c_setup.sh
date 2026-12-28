#!/usr/bin/env bash
# N4C setup on the rented A100 (docs/N_PLAN.md section 7b). Run as: cd $N4C && bash n4c_setup.sh  (N4C=/workspace/n4c,
# the bundle unpacked there). 1. bundle checksums; 2. GPU, driver and CUDA version (the pinned torch 2.14.0 / vLLM 0.35.0
# wheels are CUDA 13 builds: needs a driver that reports CUDA >= 13.0); 3. Python 3.12 (system, else uv's managed 3.12)
# and a venv at $N4C/venv with exactly requirements_n4c.lock (the pip freeze of the venv N4B ran in), compared after
# install; 4. Qwen/Qwen3-8B into $N4C/hf (public download, no token; the revision is logged); 5. import and CUDA smoke
# test. Writes $N4C/done/bundle after step 1 and $N4C/done/setup at the end; logs in $N4C/logs/setup.*. No credential is
# read or stored. Idempotent: a rerun skips finished steps.
set -u
N=${N4C:-/workspace/n4c}; cd $N || exit 1
mkdir -p logs done hf
unset HF_TOKEN HUGGING_FACE_HUB_TOKEN
log() { echo "$(date -u +%FT%TZ) $*" | tee -a logs/setup.log; }
log "setup start"
sha256sum -c SHA256SUMS > logs/setup.sums.txt 2>&1 || { log "bundle checksums FAILED"; exit 1; }
touch done/bundle; log "bundle checksums OK ($(wc -l < SHA256SUMS) files)"
nvidia-smi > logs/setup.nvidia-smi.txt 2>&1 || { log "nvidia-smi failed"; exit 1; }
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader | tee -a logs/setup.log
cv=$(grep -o 'CUDA Version: [0-9]*' logs/setup.nvidia-smi.txt | grep -o '[0-9]*$')
[ "${cv:-0}" -ge 13 ] || { log "driver reports CUDA ${cv:-?}: the pinned CUDA 13 wheels need >= 13.0; not installing"; exit 2; }
( nproc; free -g; df -h $N ) >> logs/setup.log 2>&1
if [ ! -x venv/bin/python ]; then
  if command -v python3.12 >/dev/null; then PYB=$(command -v python3.12)
  else
    python3 -m pip install --quiet --user uv >> logs/setup.pip.log 2>&1 || pip install --quiet uv >> logs/setup.pip.log 2>&1
    UV=$(command -v uv || echo $HOME/.local/bin/uv)
    $UV python install 3.12 >> logs/setup.pip.log 2>&1 || { log "uv python install failed"; exit 1; }
    PYB=$($UV python find 3.12)
  fi
  log "python $($PYB -V 2>&1) at $PYB"
  $PYB -m venv venv || { log "venv failed"; exit 1; }
fi
if [ ! -e done/venv ]; then
  venv/bin/python -m pip install --quiet --upgrade pip >> logs/setup.pip.log 2>&1
  venv/bin/python -m pip install --quiet uv >> logs/setup.pip.log 2>&1
  venv/bin/uv pip install --python venv/bin/python -r requirements_n4c.lock >> logs/setup.pip.log 2>&1 \
    || venv/bin/python -m pip install -r requirements_n4c.lock >> logs/setup.pip.log 2>&1 || { log "package install failed"; exit 1; }
  venv/bin/python -m pip freeze 2>/dev/null | grep -v -E '^(uv|pip)==' | sort > logs/setup.freeze.txt
  grep -v -E '^(uv|pip)==' requirements_n4c.lock | sort > logs/setup.lock.sorted
  if diff logs/setup.lock.sorted logs/setup.freeze.txt > logs/setup.freeze.diff; then log "venv matches the lock"
  else log "venv differs from the lock ($(grep -c '^[<>]' logs/setup.freeze.diff) lines, logs/setup.freeze.diff)"; fi
  touch done/venv
fi
if [ ! -e done/model ]; then
  HF_HOME=$N/hf venv/bin/python -c "
from huggingface_hub import snapshot_download
p = snapshot_download('Qwen/Qwen3-8B')
print('Qwen/Qwen3-8B revision', p.rstrip('/').split('/')[-1])" >> logs/setup.log 2>&1 || { log "model download failed"; exit 1; }
  touch done/model
fi
HF_HOME=$N/hf HF_HUB_OFFLINE=1 venv/bin/python -c "
import torch, vllm, transformers, peft
assert torch.cuda.is_available()
print('torch', torch.__version__, 'cuda', torch.version.cuda, 'vllm', vllm.__version__, 'transformers', transformers.__version__,
      'peft', peft.__version__, torch.cuda.get_device_name(0), round(torch.cuda.get_device_properties(0).total_memory / 2**30), 'GiB')
from transformers import AutoTokenizer
t = AutoTokenizer.from_pretrained('Qwen/Qwen3-8B'); print('tokenizer ok', len(t))" >> logs/setup.log 2>&1 || { log "smoke test failed"; exit 1; }
touch done/setup; log "setup done"

#!/usr/bin/env bash
# C2 environment on the pod: a venv under ~/c2/venv (on the volume, survives restarts) with vLLM (which brings its
# torch and transformers), peft, rank_bm25. Logs ~/c2/logs/install.log; done marker ~/c2/done/install.
set -u
mkdir -p ~/c2/logs ~/c2/done ~/c2/hf
[ -e ~/c2/done/install ] && { echo "install already done"; exit 0; }
export PIP_CACHE_DIR=~/c2/pipcache TMPDIR=~/c2/tmp; mkdir -p $TMPDIR
[ -x ~/c2/venv/bin/python ] || /usr/bin/python3 -m venv ~/c2/venv || ~/.venvs/notebook-py3.12/bin/python3 -m venv ~/c2/venv
~/c2/venv/bin/python -m pip install -q --upgrade pip
~/c2/venv/bin/python -m pip install vllm || echo "VLLM_INSTALL_FAILED"
~/c2/venv/bin/python -m pip install peft rank_bm25 numpy || exit 1
~/c2/venv/bin/python -c 'import vllm, torch, transformers, peft; print("vllm", vllm.__version__, "torch", torch.__version__, "cuda", torch.version.cuda, torch.cuda.is_available(), "transformers", transformers.__version__, "peft", peft.__version__)'   && touch ~/c2/done/install
~/c2/venv/bin/python -m pip freeze > ~/c2/logs/pip_freeze.txt
echo INSTALL_END

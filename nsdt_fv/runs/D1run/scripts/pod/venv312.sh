#!/bin/bash
# D1run recovery: the restarted pod image has no /opt/conda python3.12 (only 3.11.18), so ~/c2/venv/bin/python is a dangling link.
# Own interpreter (conda-forge CPython 3.12.16 = ~/c2/venv pyvenv.cfg version) in ~/d1s0/py312, and an overlay venv ~/d1s0/venv312
# that reads ~/c2/venv's site-packages through a .pth (~/c2/venv itself untouched).
set -e; cd ~/d1s0
P=~/d1s0/py312/bin/python3.12
$P -c "import ssl, sqlite3, ctypes, lzma, bz2; print('stdlib ok')"
[ -e venv312 ] || $P -m venv --without-pip venv312
SP=venv312/lib/python3.12/site-packages
echo "import site; site.addsitedir('/home/jovyan/c2/venv/lib/python3.12/site-packages')" > $SP/zz_c2venv.pth
cat venv312/pyvenv.cfg
CUDA_VISIBLE_DEVICES= timeout 150 venv312/bin/python -c "
import sys, torch, transformers, numpy
print(sys.version.split()[0], 'torch', torch.__version__, 'transformers', transformers.__version__, 'numpy', numpy.__version__, 'cuda', torch.cuda.is_available())
sys.path.insert(0, '/home/jovyan/d1s0')
from nsdt_fv.d1 import common, run_pilot, filters
print('d1 import ok')"

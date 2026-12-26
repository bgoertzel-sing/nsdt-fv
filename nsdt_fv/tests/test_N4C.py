"""N4C (order t-2026-12-26-nsdt-fv-n4c-pilot-8b; docs/N_PLAN.md section 7b): the 8B queue differs from N4B's only in the
model, paths and run order, and every 8B unit config differs from N4B's only in model, paths and an allowed batch change."""
import json
import re
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1]
N4B = PKG / 'runs' / 'N4B' / 'pod' / 'gen_cfg'
N4C = PKG / 'runs' / 'N4C' / 'pod' / 'gen_cfg'
PATHS = {'model', 'lora', 'prompts', 'out_dir', 'lib_dir', 'merge_dir', 'init_adapter', 'train'}


def _cfg_literals(text):
    """the generation and training config dict literals written by gcfg() and trainunit()"""
    return re.findall(r"cfg = \{.*?\}\n", text, flags=re.S)


def test_queue_settings_identical_to_n4b():
    a = (PKG / 'n4b' / 'n4b_queue.sh').read_text()
    b = (PKG / 'n4c' / 'n4c_queue.sh').read_text()
    la, lb = _cfg_literals(a), _cfg_literals(b)
    assert len(la) == len(lb) == 2
    # generation: only lib_dir's source differs; training: identical
    assert la[0].replace("os.path.expanduser('~/c3/bin')", 'lib') == lb[0]
    assert la[1] == lb[1]
    for pat in ('c.update(batch=1,grad_accum=16)', "'n': 8", "'temperature': 0.6", "'top_p': 0.95", "'seed': int(seed)"):
        assert a.count(pat) == b.count(pat) >= 1, pat
    # seeds per order and the base row's seed 0
    for pat in ('$((100 * o + 1))', '$((100 * o + 2))', '${S}__base__r0 0'):
        assert pat in a and pat in b, pat
    assert b.index('for o in 1 2') < b.index('${S}__base__r0 0'), 'base row runs last (7b item 3)'


def test_unit_configs_differ_only_in_model_paths_batch():
    if not N4C.exists():
        pytest.skip('no 8B unit configs collected yet')
    seen = 0
    for p in sorted(N4C.glob('qwen3-8b__*.json')):
        q = N4B / p.name.replace('qwen3-8b__', 'qwen3-1.7b__')
        assert q.exists(), q
        a, b = json.loads(q.read_text()), json.loads(p.read_text())
        assert b['model'] == 'Qwen/Qwen3-8B' and a['model'] == 'Qwen/Qwen3-1.7B'
        assert set(a) == set(b), p.name
        diff = {k for k in a if a[k] != b[k]} - PATHS
        if diff == {'batch', 'grad_accum'}:
            assert (b['batch'], b['grad_accum']) == (1, 16) and (a['batch'], a['grad_accum']) == (2, 8), p.name
        else:
            assert not diff, (p.name, diff)
        seen += 1
    assert seen >= 1

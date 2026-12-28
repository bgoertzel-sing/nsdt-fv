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


def test_other_figures_beside_1_7b():
    """7b item 7: N4B's distinct-candidate and no-theorem shares, the main figure without the strict-rule failures and
    the trivial stratum are each given beside the 1.7B figure, and the 1.7B side is N4B's committed value"""
    runs = PKG / 'runs'
    cmp_ = json.loads((runs / 'N4C' / 'compare.json').read_text())
    for rule, f in (('item', 'report.json'), ('strict', 'report_strict.json')):
        n4b = json.loads((runs / 'N4B' / f).read_text())
        c = cmp_[rule]
        for key in ('one_distinct_candidate_share', 'no_checkable_theorem_share', 'trivial_pass4'):
            assert c[key].keys() == n4b[key].keys(), key
            for r, v in c[key].items():
                for st, x in v.items():
                    assert x['1.7b'] == n4b[key][r][st], (rule, key, r, st)
                    assert set(x) == {'8b', '1.7b', '8b_minus_1.7b'}
                    d = x['8b_minus_1.7b']    # paired by item, with a 95% interval (review 2)
                    if x['8b'] is None:
                        assert d is None
                    else:
                        assert len(d) == 2 and len(d[1]) == 2 and d[1][0] <= d[0] <= d[1][1], (rule, key, r, st, d)
        m = c['main_without_gt_failures_pass4']
        assert m['n_gate'] == n4b['main_without_gt_failures']['n_gate']
        for k in ('FLT', 'lean4lean', 'mean'):
            assert m[k]['1.7b'] == n4b['main_without_gt_failures'][k], (rule, k)
            assert len(m[k]['8b_minus_1.7b']) == 2
    for f in ('compare_tables.md', 'compare_tables_strict.md'):
        text = (runs / 'N4C' / f).read_text()
        for title in ('one distinct candidate', 'without a checkable theorem', 'Trivial stratum',
                      'ground truth fails the strict rule'):
            assert title in text, (f, title)


def test_no_pod_identity_in_n4c_outputs():
    """the rented pod's id, address and port stay out of the repository (hive answer-1)"""
    pat = re.compile(r'\bpod\s+[a-z0-9]{12,}\b|\b\d{1,3}(\.\d{1,3}){3}:\d+')
    for p in list((PKG / 'runs' / 'N4C').glob('*.json')) + list((PKG / 'runs' / 'N4C').glob('*.md')) + [PKG / 'reports' / 'N4C.md']:
        assert not pat.search(p.read_text()), p.name

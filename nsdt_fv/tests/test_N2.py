"""N2 unit tests: the report's estimators and bootstrap on synthetic data, the solved rule, ICC, the axiom-audit
parsing of n2_check.py, and the statement-name parsing of n2_prep.py (pure functions; no pod, no GPU)."""
import importlib.util
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / 'n2'


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


R = load('n2_report')


def test_solved_rule():
    assert R.solved_sample({'result': 'pass', 'sorry': False, 'axioms': ['propext', 'Quot.sound']})
    assert R.solved_sample({'result': 'pass', 'sorry': False, 'axioms': []})
    assert not R.solved_sample({'result': 'pass', 'sorry': True, 'axioms': []})
    assert not R.solved_sample({'result': 'pass', 'sorry': False, 'axioms': ['sorryAx']})
    assert not R.solved_sample({'result': 'pass', 'sorry': False, 'axioms': ['Lean.ofReduceBool', 'propext']})
    assert not R.solved_sample({'result': 'pass', 'sorry': False, 'axioms': None})
    assert not R.solved_sample({'result': 'fail'})
    assert R.solved_sample({'result': 'pass', 'sorry': False, 'axioms': None}, 'checker_only')


def test_pooled_and_stage_average():
    cl = R.clusters({'a': ['p1', 'p1#step1', 'p2'], 'b': ['q1']})
    val = {'p1': 1, 'p1#step1': 1, 'p2': 0, 'q1': 0}
    assert abs(R.stat(cl, val, 'pooled') - 0.5) < 1e-12
    assert abs(R.stat(cl, val, 'stage') - (2 / 3 + 0) / 2) < 1e-12
    assert [p for p, _ in cl['a']] == ['p1', 'p2']


def test_bootstrap_cluster_resampling_and_seed():
    rng = random.Random(1)
    ids = {f's{s}': [f'p{s}_{i}' for i in range(40)] + [f'p{s}_{i}#have1' for i in range(0, 40, 2)] for s in range(3)}
    val = {i: rng.choice([0, 1]) for v in ids.values() for i in v}
    cl = R.clusters(ids)
    a = R.boot(cl, val, 'pooled', 500, 7)
    b = R.boot(cl, val, 'pooled', 500, 7)
    assert a == b
    assert a['ci95'][0] <= a['point'] <= a['ci95'][1]
    assert a['parents'] == 120 and a['items'] == 180


def test_icc():
    cl = R.clusters({'s': ['a', 'a#s1', 'a#s2', 'b', 'b#s1', 'b#s2', 'c', 'c#s1']})
    same = {'a': 1, 'a#s1': 1, 'a#s2': 1, 'b': 0, 'b#s1': 0, 'b#s2': 0, 'c': 1, 'c#s1': 1}
    assert R.icc(cl, same)['icc'] > 0.9
    mixed = {'a': 1, 'a#s1': 0, 'a#s2': 1, 'b': 0, 'b#s1': 1, 'b#s2': 0, 'c': 1, 'c#s1': 0}
    assert R.icc(cl, mixed)['icc'] < 0.1


def test_axiom_message_parsing():
    src = (HERE / 'n2_check.py').read_text()
    pat = re.search(r'AX_RE = re.compile\(r"(.*?)", re.S\)', src).group(1)
    rx = re.compile(pat, re.S)
    m = rx.search("'Foo.bar' depends on axioms: [propext,\n Classical.choice, Quot.sound]")
    assert sorted(a.strip() for a in m.group(1).split(',')) == ['Classical.choice', 'Quot.sound', 'propext']
    assert rx.search("'Foo.bar' does not depend on any axioms") is None


def test_statement_name():
    src = (HERE / 'n2_prep.py').read_text()
    ns = {}
    exec(re.search(r'(def thm_name_of\(stmt\):.*?return tok.split\(\'.\{\'\)\[0\])', src, re.S).group(1), ns)
    f = ns['thm_name_of']
    assert f('theorem CBinding.n1_e49094511fd8\n    (n : Nat) :\n    n = n') == 'CBinding.n1_e49094511fd8'
    assert f('theorem n1_c1afe59384eb.{u_1}\n    (a : Type u_1) : True') == 'n1_c1afe59384eb'


def test_sets_amendment():
    import json
    runs = Path(__file__).resolve().parent.parent / 'runs'
    n2 = json.loads((runs / 'N2' / 'sets.json').read_text())
    n1 = json.loads((runs / 'N1' / 'sets.json').read_text())
    for k in ('test_whole', 'test_finer', 'test_whole_trivial', 'test_finer_trivial', 'train_whole'):
        assert n2['sets'][k]['sha256'] == n1['sets'][k]['sha256']
    tw = {i for v in n2['sets']['train_whole']['ids'].values() for i in v}
    tf = [i for v in n2['sets']['train_finer']['ids'].values() for i in v]
    assert all(i.split('#')[0] in tw for i in tf)
    assert 'clean@0bc7ed779a4d51e73eef07017f4a5b6cf385fe2f:U32.value_lt_of_normalized#step1' in n2['excluded_train_finer']['ids']
    assert len(tf) + n2['excluded_train_finer']['n'] + n2['guard_dropped_train']['n'] == n1['sets']['train_finer']['n']
    assert not set(tf) & set(n2['guard_dropped_train']['ids'])
    order = n2['generation_order']['ids']
    assert len(order) == len(set(order)) == sum(n2['sets'][k]['n'] for k in ('test_whole', 'test_finer',
                                                                            'test_whole_trivial', 'test_finer_trivial'))

"""D1 tests (order t-2026-12-30-nsdt-fv-dream-pilot-prep): no GPU, no Lean, no project source. A small made-up project
stands in for a snapshot; planted cases are written by hand, not produced by the code under test."""
import json
import sys

import pytest

pytest.importorskip('rank_bm25')
from nsdt_fv.d1 import common as Q, filters as F, leak as K, lookup as U, prompts as P, run_pilot as R, view as V
from nsdt_fv.d1 import run_step0 as S0
from nsdt_fv.data.extract import sha256

A = '''import Toy.B
namespace Toy
/-- doubling -/
def dbl (n : Nat) : Nat := n + n

theorem old_fact (n : Nat) : dbl n = n + n := by
  unfold dbl; exact rfl

/-- the secret doc -/
@[simp]
theorem secret_sum (a b : Nat) : dbl (a + b) = dbl a + dbl b := by
  unfold dbl; omega_nat_with_a_long_tail a b

theorem wake_fact (a : Nat) (h : 0 < a) : 0 < dbl a := by
  unfold dbl; exact Nat.lt_of_lt_of_le h (Nat.le_add_left a a)

example (a : Nat) (h : 0 < a) : 0 < a + a := by
  unfold dbl;   exact Nat.lt_of_lt_of_le h
    (Nat.le_add_left a a)

theorem same_as_secret (a b : Nat) : dbl (a + b) = dbl a + dbl b := secret_sum a b

def user := Toy.secret_sum 1 2
end Toy
'''
B = 'namespace Toy\ndef base : Nat := 3\nend Toy\n'


def row(decl, split, stmt, proof):
    return dict(id='toy:' + decl, decl=decl, split=split, module='Toy.A', snapshot_id='toy@w1',
                statement_sha256=sha256(stmt), proof_sha256=sha256(proof))


def cut(name):
    i = A.index('theorem ' + name)
    i = A.rindex('@[simp]', 0, i) if name == 'secret_sum' else i
    b = A.index(':= by', i)
    return A[i:b].strip(), A[b:A.index('\n\n', b)].strip()


@pytest.fixture
def toy(tmp_path):
    d = tmp_path / 'toy@w1'
    (d / 'Toy').mkdir(parents=True)
    (d / 'lakefile.lean').write_text('import Lake\nopen Lake DSL\npackage toy\n@[default_target]\nlean_lib Toy\n')
    (d / 'Toy.lean').write_text('import Toy.A\n')
    (d / 'Toy/A.lean').write_text(A)
    (d / 'Toy/B.lean').write_text(B)
    man = [row('Toy.secret_sum', 'test', *cut('secret_sum')), row('Toy.wake_fact', 'wake', *cut('wake_fact'))]
    return d, man, V.build_view(d, 'toy@w1', man)


def test_view_removes_test_theorem_and_all_proofs(toy):
    t = toy[2]['files']['Toy/A.lean']
    for gone in ('secret', 'omega_nat', 'Nat.lt_of_lt_of_le', 'same_as_secret', 'exact rfl', '\0'):
        assert gone not in t, gone
    for kept in ('def dbl (n : Nat) : Nat := n + n', 'theorem old_fact', 'theorem wake_fact (a : Nat) (h : 0 < a) : 0 < dbl a'):
        assert kept in t, kept
    rel, pos = toy[2]['positions']['toy:Toy.secret_sum']
    assert t[:pos].rstrip().endswith('sorry') and t[pos:].lstrip().startswith('theorem wake_fact')


def test_view_refuses_what_it_cannot_locate(toy):
    d, man, _ = toy
    bad = dict(man[1], decl='Toy.dbl', id='x', statement_sha256='0' * 64)       # hash and theorem name both unknown
    bad2 = dict(bad, decl='Toy.nowhere.base')
    with pytest.raises(V.ViewError):
        V.build_view(d, 'toy@w1', [man[0], bad2])


def test_leak_a_b(toy):
    texts = toy[2]['texts']
    clean = {'p': 'theorem wake_fact (a : Nat) (h : 0 < a) : 0 < dbl a := by sorry'}
    K.check_no_stage_proof(clean, texts)
    K.check_no_test_statement(clean, texts)
    for planted in ('unfold dbl;\n\n exact   Nat.lt_of_lt_of_le h (Nat.le_add_left a a)', 'unfold dbl; omega_nat_with_a_long_tail a b'):
        with pytest.raises(K.Leak):
            K.check_no_stage_proof({'p': 'x := by ' + planted}, texts)
    for planted in ('lemma other (a b : Nat) :\n    dbl (a + b)\n  = dbl a + dbl b := by sorry', '#check Toy.secret_sum',
                    'namespace Toy\nexample := secret_sum 1 2\nend Toy'):
        with pytest.raises(K.Leak):
            K.check_no_test_statement({'p': planted}, texts)


def test_leak_d_e(toy):
    texts = toy[2]['texts']
    assert K.near_copy('theorem d1_dream (a b : Nat) : dbl (a + b) = dbl a + dbl b', texts)
    assert K.near_copy('theorem d1_dream (n : Nat) (h : 3 < n) : dbl n < 7 * n', texts) is None
    assert K.uses_test(['Nat.add', 'Toy.secret_sum'], texts) and K.uses_test(['Toy.dbl'], texts) is None


def test_guard_allows_only_the_scored_target(toy):
    texts, st = toy[2]['texts'], toy[2]['texts']['toy:Toy.secret_sum']['statement'].rstrip()
    m = {'i': P.proof_prompt('toy', 'Toy.A', st, '', 'import Toy.B')}
    P.guard(m, texts, set(), scoring={'i': ('Toy.secret_sum', st)})
    with pytest.raises(K.Leak):
        P.guard(m, texts, set())
    with pytest.raises(K.Leak):
        P.guard(m, texts, set(), scoring={'i': ('Toy.wake_fact', 'theorem w : True')})


def test_guard_and_same_short_name_in_the_lookup(toy):
    """Another module's theorem with a removed theorem's short name is no leak; the removed one, or a use of it, is."""
    texts, file = toy[2]['texts'], 'namespace Toy\ntheorem old_fact (n : Nat) : dbl n = n + n := by sorry'

    def go(ctx, file=file):
        P.guard({'i': P.conjecture_prompt('toy', 'Toy.A', 'def dbl (n : Nat) : Nat := n + n', ctx, file)}, texts, set())
    go('theorem secret_sum (x : Int) : x + 0 = x')
    go('structure Ok (n : Nat) where\n  other : Nat -- needed for secret_sum\n  secret_sum : n = n')
    go('/-- needed in the secret_sum proofs -/\ndef other (n : Nat) : Nat := n -- as secret_sum')
    for ctx in ('/-- see Toy.secret_sum -/\ndef other (n : Nat) : Nat := n', '/-- open\ndef user := secret_sum 1 2\n/-- x -/\ndef o := 1',
                '-- theorem secret_sum (a b : Nat) : dbl (a + b) = dbl a + dbl b\ndef o := 1',
                '-- the lemma secret_sum says dbl (a + b) = dbl a + dbl b\ndef o := 1',
                'theorem secret_sum (a b : Nat) : dbl (a + b) = dbl a + dbl b',
                'theorem fine (a b : Nat) : dbl (a + b) = dbl a + dbl b', 'def user := secret_sum 1 2',
                'theorem Toy.secret_sum (x : Int) : x + 0 = x', 'structure Bad (n : Nat) where\n  other : n = secret_sum',
                'structure Ok where\n  secret_sum : Nat\n\ndef user := secret_sum 1 2'):
        with pytest.raises(K.Leak):
            go(ctx)
    with pytest.raises(K.Leak):
        go('', file + '\ntheorem secret_sum (x : Int) : x + 0 = x')


def test_lookup_takes_statements_only(toy):
    d, _, v = toy
    L = U.Lookup(v['files'], d)
    end = len(v['files']['Toy/A.lean'])
    names = {L.decls[i]['name'] for i in L.retrieve('theorem x : dbl base = 6', 'Toy/A.lean', end)}
    assert {'Toy.dbl', 'Toy.base'} <= names and 'Toy.secret_sum' not in names
    with pytest.raises(TypeError):
        L.retrieve({'thm_stmt': 'x', 'deps_project': ['Toy.secret_sum']}, 'Toy/A.lean', end)
    assert not [i for i in L.retrieve('dbl', 'Toy/B.lean', 10**6) if L.decls[i]['rel'] == 'Toy/A.lean']


def test_canonical_and_parse():
    p = F.parse_statement
    a, b = p('```lean4\ntheorem x (a b : Nat) (h : a < b) (k : b < 3) : a ≤ b := by\n  omega\n```'), \
        p('theorem y (u v : Nat) (k : v < 3) (h2 : u < v) : u ≤ v')
    assert F.canonical(a) == F.canonical(b) != F.canonical(p('theorem y (u v : Nat) (k : v < 3) (h : u < v) : v ≤ u'))
    assert p('no theorem') is None and p('theorem a : 1 = 1 := rfl\ntheorem b : 2 = 2') is None
    assert F.shape(p('theorem a (n : Nat) : n < 5')) == F.shape(p('theorem a (m : Nat) : m < 6'))


class FakeLean:
    """Accepts a text if `rule` does; used to test how filters read Lean's answers."""

    def __init__(self, rule):
        self.rule = rule

    def __call__(self, text, timeout):
        ok = self.rule(text)
        return dict(ok=ok, sorry=False, errors=[] if ok else ['1: unknown tactic'], error_lines=[], output='')


def test_missing_tactic_refuses():
    good = FakeLean(lambda t: '1 = 2' not in t and not any(f'  {x}\n' in t for x in ('grind', 'aesop', 'exact?')))
    assert F.usable_tactics(good) == (('rfl', 'simp', 'simp_all', 'decide', 'omega'), 'std_exact?')
    for broken in (lambda t: '1 = 2' not in t and 'omega' not in t, lambda t: True, lambda t: False):
        with pytest.raises(F.ToolMissing):
            F.usable_tactics(FakeLean(broken))


def test_lc_reads_each_goal_separately():
    """Each test theorem is its own goal, so an error on one can't hide another; the controls must hold."""
    def lean(closing):
        def call(text, timeout):
            lines, bad = text.split('\n'), []
            for k, l in enumerate(lines, 1):
                if l.startswith('theorem') and not any(x in lines[k] or x in l for x in closing):
                    bad.append((k + 1, 'error'))
            return dict(ok=not bad, sorry=False, errors=['e'] * bool(bad), error_lines=bad, output='')
        return call
    st = 'theorem d1_dream (p q : Prop) (h : p) : q'
    assert F.closed_by(lean(['T.two ', '_c1']), st, ['T.one', 'T.two', 'T.three']) == (['T.two'], False)
    assert F.closed_by(lean(['_c1']), st, ['T.one', 'T.two']) == ([], False)
    for broken in ([], ['theorem']):                    # nothing closes; everything closes, `False` included
        with pytest.raises(F.ToolMissing):
            F.closed_by(lean(broken), st, ['T.one'])
    assert F.CLOSE[0].startswith('(apply')


def test_contradictory_hypotheses_branch():
    """The canary's contradictory plant is already closed by simp_all, so this branch is tested on its own."""
    st = 'theorem d1_dream (p : Prop) (h : 1 < 0) : p'
    assert F.trivial(FakeLean(lambda t: 'exfalso; omega' in t), st) == 'contradictory hypotheses: omega'
    assert F.trivial(FakeLean(lambda t: False), st) is None


def test_proof_with_commands_or_sorry_is_rejected():
    lean = FakeLean(lambda t: True)
    for bad in (':= by sorry', ':= rfl\n#eval 1', ':= h\naxiom h : False', ':= by\n  native_decide'):
        assert F.check_proof(lean, 'theorem d1_dream : 1 = 1', bad, {})


def test_proof_by_cases_starts_on_its_own_line():
    seen = []
    F.check_proof(FakeLean(lambda t: seen.append(t)), 'theorem d1_dream : p → q', '| a => x\n  | b => y', {})
    F.check_proof(FakeLean(lambda t: seen.append(t)), 'theorem d1_dream : p', ':= h', {})
    assert seen == ['theorem d1_dream : p → q\n| a => x\n  | b => y\n', 'theorem d1_dream : p := h\n']


def test_config_is_locked(tmp_path):
    cfg = Q.load_config()
    p, s = cfg['pilot'], cfg['step0']
    assert (p['need_pooled_yield'], p['need_stage_yield'], p['reader_max_bad'], p['max_gpu_hours']) == (70, 35, 6, 2.0)
    assert len(p['stages']) * p['proposals_per_stage'] * (1 + p['attempts_per_statement']) <= p['max_generations']
    n = sum(map(len, S0.items_of(s['stages'])[0].values()))
    assert n == 296 and n * 8 * 2 * 3 * cfg['gpu_seconds_per_sample'] / 3600 < s['max_gpu_hours'] == 2.1
    (tmp_path / 'c.json').write_text(json.dumps(dict(cfg, model='other')))
    with pytest.raises(Q.Refused):
        Q.load_config(tmp_path / 'c.json')


def test_ledger_kills_at_the_limit_and_remembers(tmp_path):
    L = Q.Ledger(tmp_path / 'l.json', 0.5 / 3600, beat=0.1)
    with pytest.raises(Q.BudgetSpent):
        L.run('u', [sys.executable, '-c', 'import time; time.sleep(30)'], tmp_path / 'log')
    again = Q.Ledger(tmp_path / 'l.json', 0.5 / 3600)
    assert 0.5 <= again.d['seconds'] < 5
    with pytest.raises(Q.BudgetSpent):
        again.run('u2', [sys.executable, '-c', 'pass'], tmp_path / 'log')


def test_generation_resumes_and_refuses_changed_prompts(tmp_path):
    cfg = Q.load_config()
    pr = {f'i{k}': ('d1_dream', P.proof_prompt('toy', 'M', f'theorem d1_dream : {k} = {k}', '', '')) for k in range(3)}

    def go(prompts, led):
        return Q.generate(tmp_path, 'u', prompts, 2, 1, None, cfg, led, [Q.HERE / 'stub_gen.py'], 64, Q.HERE.parent / 'c2')
    led = Q.Ledger(tmp_path / 'l.json', 1)
    first = go(pr, led)
    spent = led.d['seconds']
    assert len(first) == 6 and go(pr, led) == first and led.d['seconds'] == spent
    with pytest.raises(Q.Refused):
        go(dict(list(pr.items())[:2]), led)
    (tmp_path / 'STOP').write_text('')
    with pytest.raises(Q.Stopped):
        go(pr, led)


def test_generator_gets_n3_settings_and_merged_model_is_deleted(tmp_path):
    gen = tmp_path / 'gen.py'
    gen.write_text('''import gzip, json, os, sys
from pathlib import Path
c = json.load(open(sys.argv[1]))
assert os.environ['C2_REQUIRE_VLLM'] == '1' and c['lora'] and Path(c['merge_dir']).mkdir(parents=True) is None
Path(c['out_dir']).mkdir(parents=True)
with gzip.open(c['out_dir'] + '/chunk_00000.jsonl.gz', 'wt') as f:
    for l in gzip.open(c['prompts'], 'rt'):
        for k in range(c['n']):
            f.write(json.dumps(dict(id=json.loads(l)['id'], k=k)) + chr(10))
''')
    out = Q.generate(tmp_path, 'u', {'i': ('t', [])}, 2, 1, tmp_path / 'adapter', Q.load_config(),
                     Q.Ledger(tmp_path / 'l.json', 1), [gen], 64, tmp_path)
    assert len(out) == 2 and (tmp_path / 'merged').is_dir() and not (tmp_path / 'merged' / 'u').exists()


def test_yield_counts_and_stop_rules(tmp_path):
    c = Q.load_config()['pilot']
    st, pr = Q.Log(tmp_path / 'statements.stage3.jsonl'), Q.Log(tmp_path / 'proofs.stage3.jsonl')
    for k in range(10):
        st.add(f's|{k}', seed=1, decl=0, statement=f'theorem d1_dream (n : Nat) : n < {k}' if k < 5 else None,
               canon=str(k), reason=None if k < 5 else 'trivial: simp')
        for t in range(2 if k < 5 else 0):
            pr.add(f's|{k}|{t}', reason=None, proof='x')
    r, acc = R.stage_result(tmp_path, 3, c)
    assert (r['proposals'], r['attempts'], r['proved_statements'], r['over_shape_cap'], r['accepted']) == (10, 10, 5, 2, 3)
    per = lambda *a: {j: dict(proposals=1000, accepted=x, yield_per_1000=x) for j, x in zip((3, 4, 5), a)}  # noqa: E731
    assert R.verdict(per(70, 70, 70), c, True)['verdict'].startswith('go')
    assert R.verdict(per(70, 70, 69), c, True)['verdict'] == 'stop'
    assert R.verdict(per(200, 200, 34), c, True)['verdict'] == 'stop'
    assert R.verdict(per(200, 200, 200), c, False)['verdict'].startswith('none')


def test_step0_needs_the_checker_canary(tmp_path):
    f = tmp_path / 'rows.jsonl'
    assert S0.checker_canary(f)
    ok = dict(sorry=False, axioms=['propext'], axioms_error=None)
    good = [dict(ok, job='gt|a', result='pass'), dict(ok, job='neg_sorry|a', result='pass', sorry=True),
            dict(ok, job='neg_done|a', result='fail'), dict(ok, job='neg_axiom|a', result='pass', axioms=['cheat'])]
    f.write_text('\n'.join(map(json.dumps, good)))
    assert S0.checker_canary(f) == []
    for k, change in ((0, dict(result='fail')), (1, dict(sorry=False)), (3, dict(axioms=[]))):
        f.write_text('\n'.join(json.dumps(dict(r, **change) if i == k else r) for i, r in enumerate(good)))
        assert S0.checker_canary(f) == [good[k]['job']]
    f.write_text(json.dumps(good[0]))
    assert len(S0.checker_canary(f)) == 3


def test_step0_interval():
    r = S0.interval([1, 1, 1, 1], [2, 2, 3, 3], ['a', 'b', 'c', 'c'], 200, 1)
    assert (r['items'], r['modules'], r['difference'], r['low'], r['high']) == (4, 3, 100, 100, 100)
    r = S0.interval([1, 0, 0, -1] * 5, [2] * 20, [str(k) for k in range(20)], 2000, 1)
    assert r['low'] < 0 < r['high'] and r['difference'] == 0


def test_no_training_code():
    for f in Q.HERE.glob('*.py'):
        t = f.read_text()
        assert 'c3_train' not in t and 'c2_train' not in t and 'optimizer' not in t, f.name

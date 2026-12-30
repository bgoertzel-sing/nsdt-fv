"""D1 tests (order t-2026-12-30-nsdt-fv-dream-pilot-prep): no GPU, no Lean, no project source. A small made-up project
stands in for a snapshot; planted cases are written by hand, not produced by the code under test."""
import json
import sys

import pytest

pytest.importorskip('rank_bm25')
from nsdt_fv.d1 import canary as C, common as Q, filters as F, leak as K, lookup as U, prompts as P, run_pilot as R, view as V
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


def test_obligation_in_a_file_at_another_path_is_located_and_cut(toy):
    """clean@w2: the benchmark's build puts SourceSinkPath.lean in the root, the task file names Clean.Utils.SourceSinkPath."""
    d, man, v0 = toy
    moved = [dict(m, module='Toy.Utils.A') for m in man]
    v = V.build_view(d, 'toy@w1', moved)
    assert v['files'] == v0['files'] and v['texts'] == v0['texts'] and not v['missing'] and not v['absent']
    assert 'toy:Toy.secret_sum' in v['removed'] and 'toy:Toy.secret_sum' in C.raw_theorems(d, 'toy@w1', moved)
    by_name = V.build_view(d, 'toy@w1', [dict(moved[0], statement_sha256='0' * 64), moved[1]])
    assert by_name['by_name'] == ['toy:Toy.secret_sum'] and 'secret' not in by_name['files']['Toy/A.lean']


def test_obligation_without_a_module_file_present_refuses_not_in_snapshot_is_absent(toy):
    d, man, _ = toy
    lost = dict(man[1], id='x', module='Toy.Utils.A', statement_sha256='0' * 64)
    with pytest.raises(V.ViewError):                       # `base` is in the snapshot, under a name that locates nothing
        V.build_view(d, 'toy@w1', [man[0], dict(lost, decl='Toy.nowhere.base')])
    v = V.build_view(d, 'toy@w1', [man[0], dict(lost, decl='Toy.not_in_any_file')])
    assert v['absent'] == ['x'] and v['missing'] == []


def test_leak_a_b(toy):
    texts = toy[2]['texts']
    clean = {'p': 'theorem wake_fact (a : Nat) (h : 0 < a) : 0 < dbl a := by sorry'}
    K.check_no_stage_proof(clean, texts, {})
    K.check_no_test_statement(clean, texts)
    for planted in ('unfold dbl;\n\n exact   Nat.lt_of_lt_of_le h (Nat.le_add_left a a)', 'unfold dbl; omega_nat_with_a_long_tail a b'):
        with pytest.raises(K.Leak):
            K.check_no_stage_proof({'p': 'x := by ' + planted}, texts, {})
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
    P.guard(m, texts, set(), {}, scoring={'i': ('Toy.secret_sum', st)})
    with pytest.raises(K.Leak):
        P.guard(m, texts, set(), {})
    with pytest.raises(K.Leak):
        P.guard(m, texts, set(), {}, scoring={'i': ('Toy.wake_fact', 'theorem w : True')})


def test_guard_and_same_short_name_in_the_lookup(toy):
    """Another module's theorem with a removed theorem's short name is no leak; the removed one, or a use of it, is."""
    texts, file = toy[2]['texts'], 'namespace Toy\ntheorem old_fact (n : Nat) : dbl n = n + n := by sorry'

    def go(ctx, file=file):
        P.guard({'i': P.conjecture_prompt('toy', 'Toy.A', 'def dbl (n : Nat) : Nat := n + n', ctx, file)}, texts, set(), {})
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


def test_field_labels_in_the_lookup_are_no_use_of_a_removed_theorem(toy):
    texts, file = toy[2]['texts'], 'namespace Toy\ntheorem old_fact (n : Nat) : dbl n = n + n := by sorry'

    def go(ctx):
        P.guard({'i': P.conjecture_prompt('toy', 'Toy.A', 'def dbl (n : Nat) : Nat := n + n', ctx, file)}, texts, set(), {})
    for ctx in ('def c : Ok where\n  main := 1\n  secret_sum := by sorry', 'def c : Ok where\n  secret_sum row := by sorry',
                'def c : Ok := {\n  base with Spec := S (F:=F), secret_sum, other\n}'):
        go(ctx)
    for ctx in ('def c : Ok where\n  secret_sum := secret_sum 1 2', 'def c : Ok where\n  other := secret_sum',
                'def c : Ok := {\n  base with other := secret_sum }', 'def c : Ok := {\n  base with other := (1, secret_sum, 2) }',
                'def c : Ok := {\n  base with other := ⟨1, secret_sum, 2⟩ }', 'def c : Ok := {\n  base with Toy.secret_sum, other }',
                'def c : Ok where\n  secret_sum := by sorry\n\ndef user := secret_sum 1 2'):
        with pytest.raises(K.Leak):
            go(ctx)


def test_view_replaces_shorthand_use_of_a_removed_theorem():
    text = 'namespace Toy\ndef c : Ok := {\n  base with Spec, secret_sum, other\n}\nend Toy\n'
    assert [d for _, _, d in V.citations(text, {'Toy.secret_sum'}, set())] == ['Toy.secret_sum']


def test_lookup_takes_statements_only(toy):
    d, _, v = toy
    L = U.Lookup(v['files'], d)
    end = len(v['files']['Toy/A.lean'])
    names = {L.decls[i]['name'] for i in L.retrieve('theorem x : dbl base = 6', 'Toy/A.lean', end)}
    assert {'Toy.dbl', 'Toy.base'} <= names and 'Toy.secret_sum' not in names
    with pytest.raises(TypeError):
        L.retrieve({'thm_stmt': 'x', 'deps_project': ['Toy.secret_sum']}, 'Toy/A.lean', end)
    assert not [i for i in L.retrieve('dbl', 'Toy/B.lean', 10**6) if L.decls[i]['rel'] == 'Toy/A.lean']


def test_embeddings_need_transformers_only(toy, monkeypatch):
    """The pod has no sentence_transformers. First-token pooling and unit length are what the model's own configs say."""
    np, torch = pytest.importorskip('numpy'), pytest.importorskip('torch')
    pytest.importorskip('transformers')
    from huggingface_hub import try_to_load_from_cache
    if not isinstance(try_to_load_from_cache(U.BGE[0], 'config.json', revision=U.BGE[1]), str):
        pytest.skip('bge-small is not on this machine')
    monkeypatch.setitem(sys.modules, 'sentence_transformers', None)
    e = U.bge_embed(batch=2)
    texts = ['theorem a : 1 + 1 = 2', 'theorem b (n : Nat) : n + 0 = n', 'def c : Nat := 3']
    x = e(texts, False)
    assert x.shape == (3, 384) and np.allclose(np.linalg.norm(x, axis=1), 1, atol=1e-5)
    assert np.allclose(x[:1], e(texts[:1], False), atol=1e-4)          # padding in a batch changes nothing
    assert not np.allclose(x, e(texts, True), atol=1e-2)               # queries carry the instruction
    d, _, v = toy
    L = U.Lookup(v['files'], d, e)
    assert L.emb.shape == (len(L.decls), 384)
    names = {L.decls[i]['name'] for i in L.retrieve('theorem x : dbl base = 6', 'Toy/A.lean', len(v['files']['Toy/A.lean']))}
    assert {'Toy.dbl', 'Toy.base'} <= names and 'Toy.secret_sum' not in names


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


E = """import Toy.B
namespace Toy
class Good (n : Nat) : Prop where
  good : 0 < n

def circuit (n : Nat) : Circuit n where
  main := n + 1
  size_eq := by simp only [first_secret_lemma, second_secret_lemma, third_secret_lemma]
  soundness := by
    intro a b
    -- a remark
    exact secret_step_one a (by omega) |>.trans (secret_step_two b)

    exact secret_after_blank a b
  output := n + 2

def circuit2 (n : Nat) : Circuit n where
  main := n + 3
  soundness := (secret_term_step_one n).trans <| (secret_term_step_two n).trans secret_term_end
  output := n + 4

instance : Good 3 := .mk (Nat.lt_of_lt_of_le secret_instance_a secret_instance_b)

instance good4 : Good 4 where
  good := Nat.lt_of_lt_of_le secret_field_a secret_field_b

example (a : Nat) : a = a := secret_example_term a

def pair (n : Nat) : Fin 3 × Nat := (⟨n, by secret_inline_tactic; exact secret_inline_fact n⟩, n + 5)
def after (n : Nat) : Nat := n + 6
def dflt (n : Nat) (h : 0 < n := by norm_num) : Nat := n + 7
end Toy
"""


def test_embedded_proofs_are_cut_and_the_rest_stays(tmp_path):
    files = {'Toy/E.lean': E}
    n = V.redact_embedded(files)
    t = files['Toy/E.lean']
    assert 'secret' not in t, t
    for kept in ('main := n + 1', 'output := n + 2', 'main := n + 3', 'output := n + 4', 'n + 5)', 'def after (n : Nat) : Nat := n + 6',
                 'good : 0 < n', 'instance : Good 3', 'example (a : Nat) : a = a', '(h : 0 < n := by norm_num) : Nat := n + 7', 'end Toy'):
        assert kept in t, kept
    assert n['by'] >= 3 and n['body'] == 3 and n['field'] == 1


def test_l_a_sees_embedded_proofs_without_the_view(tmp_path):
    d = tmp_path / 'toy@w1'
    (d / 'Toy').mkdir(parents=True)
    (d / 'lakefile.lean').write_text('import Lake\nopen Lake DSL\npackage toy\n@[default_target]\nlean_lib Toy\n')
    (d / 'Toy.lean').write_text('import Toy.E\n')
    (d / 'Toy/E.lean').write_text(E)
    emb = K.embedded_proofs(d)
    K.check_no_stage_proof({'p': 'def after (n : Nat) : Nat := n + 6'}, {}, emb)
    i = E.index('def circuit')
    for leaked in (E[i:i + 260], E[i:E.index('def circuit2')].replace('    -- a remark\n', ''), E[E.index('def pair'):]):
        with pytest.raises(K.Leak):
            K.check_no_stage_proof({'p': leaked}, {}, emb)


def test_unbalanced_bracket_does_not_cut_the_rest_of_the_file():
    files = {'Toy/F.lean': 'def f : Nat := by\n  secret_tactic "("\n  exact 1\n\ndef g : Nat := 2\n'}
    V.redact_embedded(files)
    assert 'secret' not in files['Toy/F.lean'] and 'def g : Nat := 2' in files['Toy/F.lean']


def test_l_a_accepts_a_kept_default_in_a_signature(tmp_path):
    d = tmp_path / 'toy@w1'
    (d / 'Toy').mkdir(parents=True)
    (d / 'lakefile.lean').write_text('import Lake\nopen Lake DSL\npackage toy\n@[default_target]\nlean_lib Toy\n')
    (d / 'Toy.lean').write_text('import Toy.G\n')
    src = 'def g (n : Nat) (h : 0 < n := by norm_num) : SomeLongResultType n (n + 1) (n + 2) :=\n  someLongDefinitionBody n\n'
    (d / 'Toy/G.lean').write_text(src)
    files = {'Toy/G.lean': src}
    V.redact_embedded(files)
    assert files['Toy/G.lean'] == src
    K.check_no_stage_proof(files, {}, K.embedded_proofs(d))


def test_decreasing_by_is_cut_and_l_a_sees_it(tmp_path):
    d = tmp_path / 'toy@w1'
    (d / 'Toy').mkdir(parents=True)
    (d / 'lakefile.lean').write_text('import Lake\nopen Lake DSL\npackage toy\n@[default_target]\nlean_lib Toy\n')
    (d / 'Toy.lean').write_text('import Toy.H\n')
    src = ('def h (n : Nat) : Nat :=\n  if n = 0 then 0 else h (n / 2)\ntermination_by n\ndecreasing_by\n'
           '  secret_tactic_one n\n  exact secret_lemma_two (Nat.pos_of_ne_zero (by assumption))\n\ndef k : Nat := 2\n')
    (d / 'Toy/H.lean').write_text(src)
    emb = K.embedded_proofs(d)
    with pytest.raises(K.Leak):
        K.check_no_stage_proof({'p': src}, {}, emb)
    files = {'Toy/H.lean': src}
    V.redact_embedded(files)
    assert 'secret' not in files['Toy/H.lean'] and 'def k : Nat := 2' in files['Toy/H.lean']
    K.check_no_stage_proof(files, {}, emb)


def _toy(tmp_path, src):
    d = tmp_path / 'toy@w1'
    (d / 'Toy').mkdir(parents=True)
    (d / 'lakefile.lean').write_text('import Lake\nopen Lake DSL\npackage toy\n@[default_target]\nlean_lib Toy\n')
    (d / 'Toy.lean').write_text('import Toy.C\n')
    (d / 'Toy/C.lean').write_text(src)
    return d


def test_commented_out_copy_of_a_cut_proof_is_cut(tmp_path):
    p = 'simp [secretLemmaOne, secretLemmaTwo, secretLemmaThree]'
    src = f'def a : 1 = 1 := by\n  {p}\n\n-- def b : 1 = 1 := by\n--   {p}\n\ndef c : Nat := 2\n'
    emb = K.embedded_proofs(_toy(tmp_path, src))
    commented = src[src.index('-- def b'):]
    with pytest.raises(K.Leak):
        K.check_no_stage_proof({'p': commented}, {}, emb)
    # right after the proof the copy goes with the cut block (0 counted); further down scrub_comments has to find it (1)
    code, copy = src[:src.index('-- def b')], src[src.index('-- def b'):src.index('def c')]
    for text, n in ((src, 0), (code + copy + 'def c : Nat := 2\n\n' + copy, 1)):
        files = {'Toy/C.lean': text}
        assert V.redact_embedded(files)['comment'] == n
        assert 'secret' not in files['Toy/C.lean'] and 'def c : Nat := 2' in files['Toy/C.lean']
        K.check_no_stage_proof(files, {}, emb)


def test_l_a_ignores_sorry_followed_by_a_comment_but_not_a_proof_with_one(tmp_path):
    note = '/-\nexercise: a long remark that is well over forty characters in all\n-/\n'
    assert K.embedded_proofs(_toy(tmp_path / 'x', f'example : 1 = 1 := by\n  sorry\n\n{note}')) == {}
    src = f'example : 1 = 1 := by\n  exact secretLemmaOne (secretLemmaTwo secretLemmaThree)\n\n{note}'
    with pytest.raises(K.Leak):
        K.check_no_stage_proof({'p': src}, {}, K.embedded_proofs(_toy(tmp_path / 'y', src)))


def test_proof_commented_out_line_by_line_is_cut_and_l_a_sees_it(tmp_path):
    body = ['  intro secretOne secretTwo', '  exact secretLemma secretOne secretTwo secretThree']
    src = ('def a : 1 = 1 := by\n' + '\n'.join(body) + '\n\n-- theorem b : 1 = 1 := by\n'
           + '\n'.join('-- ' + l for l in body) + '\n\ndef c : Nat := 2\n')
    emb = K.embedded_proofs(_toy(tmp_path, src))
    commented = src[src.index('-- theorem b'):]
    texts = {'t': dict(decl='t', split='wake', proof=':= by\n' + '\n'.join(body))}
    for te, em in (({}, emb), (texts, {})):      # each source of L-a on its own
        with pytest.raises(K.Leak):
            K.check_no_stage_proof({'p': commented}, te, em)
    files = {'Toy/C.lean': src}
    V.redact_embedded(files)
    assert 'secret' not in files['Toy/C.lean'] and 'def c : Nat := 2' in files['Toy/C.lean']
    K.check_no_stage_proof(files, texts, emb)
    files = {'Toy/C.lean': commented}
    assert V.scrub_comments(files, [' '.join(texts['t']['proof'].split())]) == 1
    assert 'secret' not in files['Toy/C.lean'] and 'def c : Nat := 2' in files['Toy/C.lean']


def test_commented_out_variant_of_a_proof_is_cut():
    src = ('-- a remark, proved by hand\n-- theorem f b\n--   : b = b := by\n--   intro secretOne\n--   constructor\n'
           '--   . secretTwo\n-- end of remark\n\ndef c : Nat := 2 -- := by secret\n')
    files = {'Toy/C.lean': src}
    assert V.cut_line_comments(files) == 1
    assert files['Toy/C.lean'] == ('-- a remark, proved by hand\n-- theorem f b\n--   : b = b := by sorry\n'
                                   '-- end of remark\n\ndef c : Nat := 2 -- := by secret\n')
    assert V.cut_line_comments(files) == 0

"""N1 unit tests: the pure parts of the finer-obligation extractor and the size simulations (no Lean, no pod)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'n1'))
import n1_finer as F  # noqa: E402
import n1_sizes as S  # noqa: E402


def test_split_goals_multi_and_flat():
    g = 'case left\np q : Prop\nhp : p\n⊢ q\ncase right\np q : Prop\n⊢ p'
    gs = F.split_goals(g)
    assert len(gs) == 2 and gs[0][0] == 'case left' and gs[1][-1] == '⊢ p'


def test_standalone_renames_inaccessible_and_instances():
    lines = ['α : Type u_1', 'inst✝ : OFE α', 'a✝ : α', 'h : a✝ = a✝', '⊢ a✝ = a✝']
    case, binders, tgt, univ, intro = F.standalone(lines)
    assert binders[1] == '[OFE α]'
    assert '✝' not in ' '.join(binders) + tgt
    assert univ == ['u_1'] and intro == ''


def test_standalone_let_goes_to_telescope():
    lines = ['n : Nat', 'm : Nat := n + 1', 'h : m > 0', '⊢ m = n + 1']
    case, binders, tgt, univ, intro = F.standalone(lines)
    assert binders == ['(n : Nat)']
    assert tgt.startswith('let m : Nat := n + 1;') and intro == 'intro m h'


def test_parse_have_forms():
    b, ty, pf = F.parse_have('have h : a < b := lt_of_le h1')
    assert (b, ty, pf.strip()) == ('', 'a < b', 'lt_of_le h1')
    b, ty, pf = F.parse_have('have key (x : Nat) : f x = x := by\n  simp')
    assert b == '(x : Nat)' and ty == 'f x = x' and pf.strip().startswith('by')
    for bad in ('have := foo', 'have h := foo'):
        try:
            F.parse_have(bad)
            assert False
        except ValueError as e:
            assert str(e) == 'have_untyped'


def test_block_end_and_reindent():
    cmd = 'by\n  have h : p := by\n    simp\n    exact x\n  exact h'
    a = cmd.index('have')
    be = F.block_end(cmd, a, 2)
    assert cmd[a:be].endswith('exact x')
    assert F.reindent('simp\n    exact x', 4) == '  simp\n  exact x'


def test_candidates_namespace_and_steps():
    cmd = 'theorem A.B.foo (p : Prop) (h : p) : p ∧ p := by\n  constructor\n  exact h\n  exact h'
    tac = [{'tactic': 'constructor', 'pos': {'line': 2, 'column': 2}, 'endPos': {'line': 2, 'column': 13},
            'goals': 'p : Prop\nh : p\n⊢ p ∧ p', 'proofState': 0},
           {'tactic': 'exact h', 'pos': {'line': 3, 'column': 2}, 'endPos': {'line': 3, 'column': 9},
            'goals': 'case left\np : Prop\nh : p\n⊢ p\ncase right\np : Prop\nh : p\n⊢ p', 'proofState': 1},
           {'tactic': 'exact h', 'pos': {'line': 4, 'column': 2}, 'endPos': {'line': 4, 'column': 9},
            'goals': 'case right\np : Prop\nh : p\n⊢ p', 'proofState': 2}]
    out = F.candidates(cmd, tac, {'id': 'r@c:A.B.foo', 'thm_stmt': 'theorem A.B.foo (p : Prop) (h : p) : p ∧ p'})
    steps = [o for o in out if o['kind'] == 'step']
    assert steps[0]['skip'] == 'multi_goal'
    ok = steps[1]
    assert ok['name'].startswith('A.B.n1_') and ok['piece'] == '  exact h'
    # positions outside the command (macro expansions) are ignored, not an error
    tac.append({'tactic': 'x', 'pos': {'line': 99, 'column': 0}, 'endPos': {'line': 99, 'column': 1}, 'goals': ''})
    F.candidates(cmd, tac, {'id': 'r@c:A.B.foo', 'thm_stmt': 'theorem A.B.foo : True'})


def test_sizes_f_null_bias_positive_and_crossfit_unbiased():
    rng = np.random.default_rng(0)
    des = {'stage_p4': [0.2] * 4, 'clusters': [np.ones(60, dtype=int)] * 4}
    e = S.f_sim(rng, des, 2.0, 0.0, 0.0, 0.0, 400, k=8)
    assert e['plugin'].mean() > 0.01          # max over noisy cells: biased upward at no forgetting
    assert abs(e['crossfit'].mean()) < 0.01   # row chosen on other samples: unbiased at no forgetting


def test_sizes_g1_half_width_shrinks_with_n():
    rng = np.random.default_rng(0)
    small = S.g1_sim(rng, [np.ones(50, dtype=int)] * 4, 0.1, 0.0, 0.7, 0.0, 400)
    big = S.g1_sim(rng, [np.ones(200, dtype=int)] * 4, 0.1, 0.0, 0.7, 0.0, 400)
    assert big['pooled']['half_width'] < small['pooled']['half_width']

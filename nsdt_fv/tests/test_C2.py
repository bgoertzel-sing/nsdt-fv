"""C2 unit tests (pod port of the notebook's C2 helpers): proof-only extraction never takes the model's statement,
rejects sorry/axiom and disallowed helpers; the bootstrap and pass@k helpers; the checker's tail assembly."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'c2'))
import c2_lib as L2  # noqa: E402
import c2_units as U  # noqa: E402

OB = {'thm_name': 'Foo.bar_baz'}


FENCE = '`' * 3


def ans(code, think=True):
    return ('<think>\nreasoning\n</think>\n' if think else '') + 'Here:\n' + FENCE + 'lean4\n' + code + '\n' + FENCE + '\n'


def test_proof_only_statement_ignored():
    # the model restates the theorem with a different (weaker) statement: only the proof is taken
    c, why = L2.extract_candidate(ans('theorem bar_baz : True := by\n  trivial'), OB)
    assert why == 'ok' and c['proof'] == ':= by\n  trivial' and c['aux'] == ''
    assert 'True' not in c['proof']


def test_unfinished_reasoning_and_no_block():
    assert L2.extract_candidate('<think>\nlong', OB)[0] is None
    assert L2.extract_candidate('<think>x</think> no code', OB)[1] == 'no Lean block'


def test_sorry_rejected_both_paths():
    assert L2.extract_candidate(ans('theorem bar_baz : P := by\n  sorry'), OB)[1] == 'sorry or axiom'
    assert L2.extract_candidate(ans('by\n  sorry'), OB)[1] == 'sorry or axiom'
    assert L2.extract_candidate(ans('by\n  admit'), OB)[1] == 'sorry or axiom'


def test_helpers_kept_and_restricted():
    c, why = L2.extract_candidate(ans('theorem helper : 1 = 1 := rfl\n\ntheorem bar_baz : P := by\n  exact helper'), OB)
    assert why == 'ok' and 'theorem helper' in c['aux'] and c['proof'] == ':= by\n  exact helper'
    assert L2.extract_candidate(ans('axiom cheat : False\n\ntheorem bar_baz : P := cheat.elim'), OB)[1] in (
        'helper kind not allowed', 'sorry or axiom')
    assert L2.extract_candidate(ans('instance i : Inhabited Nat := ⟨0⟩\n\ntheorem bar_baz : P := by\n  simp'), OB)[1] == \
        'helper kind not allowed'
    assert L2.extract_candidate(ans('@[instance] def i : Inhabited Nat := ⟨0⟩\n\ntheorem bar_baz : P := by\n  simp'), OB)[1] == \
        'helper kind not allowed'


def test_scope_lines_dropped_from_helpers():
    c, why = L2.extract_candidate(ans('import Mathlib\nopen Nat\n\nlemma h : 1 = 1 := rfl\n\ntheorem bar_baz : P := by\n  exact h'), OB)
    assert why == 'ok' and 'import' not in c['aux'] and 'open' not in c['aux']


def test_unclosed_final_block():
    c, why = L2.extract_candidate('<think>x</think>\n' + FENCE + 'lean4\ntheorem bar_baz : P := by\n  simp', OB)
    assert why == 'ok' and c['proof'] == ':= by\n  simp'


def test_cand_hash_stable():
    a = {'proof': ':= by simp', 'aux': ''}
    assert L2.cand_hash(a) == L2.cand_hash(dict(a)) and L2.cand_hash(a) != L2.cand_hash({'proof': ':= by rfl', 'aux': ''})


def test_sft_target_has_empty_think_and_statement_from_source():
    t = L2.sft_target({'thm_stmt': 'theorem x : True', 'ground_truth_proof': ':= trivial'})
    assert t.startswith('<think>\n\n</think>') and 'theorem x : True := trivial' in t


def test_bootstrap_known_answer():
    tb = {'s1': ['a', 'b', 'c', 'd'], 's2': ['e', 'f']}
    a = {i: True for i in 'abcdef'}
    b = {i: False for i in 'abcdef'}
    d, lo, hi = U.boot(a, b, tb, n=200)
    assert d == 1.0 and lo == 1.0 and hi == 1.0
    d, lo, hi = U.boot(b, b, tb, n=200)
    assert d == 0.0 and lo == 0.0 and hi == 0.0
    a2 = dict(b, a=True, b=True)            # stage 1: 2/4, stage 2: 0/2 -> stage average 0.25, pooled 2/6
    assert abs(U.boot(a2, b, tb, n=50)[0] - 0.25) < 1e-12
    assert abs(U.boot(a2, b, tb, n=50, stage_average=False)[0] - 2 / 6) < 1e-12
    assert abs(U.stage_avg(a2, tb) - 0.25) < 1e-12 and abs(U.pooled(a2, list('abcdef')) - 2 / 6) < 1e-12


def test_baseline_closed_from_c1_rows(tmp_path):
    """The trivial set comes from C1's baseline checker rows (last row per job), not the stream's always-False field."""
    import json
    import pytest
    f = tmp_path / 'rows.jsonl'
    rows = [{'job': 'b:a', 'result': 'open'}, {'job': 'b:a', 'result': 'closed'}, {'job': 'b:b', 'result': 'closed'},
            {'job': 'b:b', 'result': 'open'}, {'job': 'b:c', 'result': 'in_mutual'}, {'job': 'gt|d', 'result': 'pass'}]
    f.write_text('\n'.join(json.dumps(r) for r in rows) + '\n')
    closed, last = U.baseline_closed(f)
    assert closed == {'a'}
    assert last == {'a': 'closed', 'b': 'open', 'c': 'in_mutual'}
    with pytest.raises(SystemExit):
        U.baseline_closed(tmp_path / 'missing.jsonl')


def test_budget_stats_cells():
    recs = [{'forced': True, 'finish': 'length', 'extract': 'no theorem in block'},
            {'forced': True, 'finish': 'stop', 'extract': 'ok'},
            {'forced': False, 'finish': 'length', 'extract': 'empty proof'},
            {'forced': False, 'finish': 'stop', 'extract': 'proof only'}]
    b = U.budget_stats(recs)
    assert b['mode'] == 'budget' and b['reasoning_forced'] == 0.5 and b['answer_cut'] == 0.5
    assert b['generation_cut'] is None
    assert b['by_cell']['forced/cut'] == {'no theorem in block': 1}
    assert b['candidates_by_cell'] == {'closed/complete': 1, 'closed/cut': 0, 'forced/complete': 1, 'forced/cut': 0}
    s = U.budget_stats([{'finish': 'length', 'extract': 'reasoning not finished'}, {'finish': 'stop', 'extract': 'ok'}])
    assert s['mode'] == 'single' and s['reasoning_forced'] is None and s['answer_cut'] is None
    assert s['generation_cut'] == 0.5

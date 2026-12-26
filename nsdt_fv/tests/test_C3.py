"""C3 helpers (order t-2026-12-20-nsdt-fv-c3): L1 training pool, U1 evaluation eligibility, fixed subset, metrics."""
import importlib.util
from pathlib import Path

_p = Path(__file__).resolve().parents[1] / 'c3' / 'c3_lib.py'
_s = importlib.util.spec_from_file_location('c3_lib', _p)
L3 = importlib.util.module_from_spec(_s)
_s.loader.exec_module(L3)


def ob(i, split, stmt, proof):
    return {'id': i, 'split': split, 'thm_stmt': stmt, 'ground_truth_proof': proof}


def test_stmt_body_ignores_name_and_whitespace():
    assert L3.stmt_body('theorem foo (n : Nat) :\n  n = n') == L3.stmt_body('@[simp] lemma bar (n : Nat) : n = n')


def test_training_pool_drops_twins_and_containments():
    long_p = ':= by\n  induction n with\n  | zero => simp [helper_one, helper_two]\n  | succ k ih => omega'
    held = [ob('t1', 'test', 'theorem a (x : Nat) : x + 0 = x', long_p),
            ob('b1', 'benchmark', 'theorem bb (y : Nat) : y * 1 = y', ':= by simp')]
    wake = [ob('w1', 'wake', 'theorem w1 (x : Nat) : x + 0 = x', ':= by simp'),      # test statement twin
            ob('w2', 'wake', 'theorem w2 (y : Nat) : y * 1 = y', ':= by simp'),      # benchmark statement twin
            ob('w3', 'wake', 'theorem w3 : True', ':= trivial'),                     # contains held proof in target
            ob('w4', 'wake', 'theorem w4 : 1 = 1', ':= rfl')]                        # clean
    text = {'w1': ('p', 't'), 'w2': ('p', 't'), 'w3': ('p', 'theorem w3 ' + long_p), 'w4': ('p', ':= rfl')}
    keep, drop = L3.training_pool(wake, held, text)
    assert keep == ['w4']
    assert drop['w1'] == ['test_statement_twin']
    assert drop['w2'] == ['benchmark_statement_twin']
    assert drop['w3'] == ['held_out_proof_contained']


def test_eval_eligible_excludes_identical_proofs_any_length():
    kept = [ob('w4', 'wake', 'theorem w4 : 1 = 1', ':= rfl')]
    test = [ob('t1', 'test', 'theorem t1 : 2 = 2', ':=  rfl'), ob('t2', 'test', 'theorem t2 : 3 = 3', ':= by decide'),
            ob('t3', 'test', 'theorem t3 : 1 = 1', ':= by norm_num')]
    ok, excl = L3.eval_eligible(test, kept)
    assert set(ok) == {'t2'}
    assert excl['t1'] == ['identical_proof_in_training']
    assert excl['t3'] == ['statement_twin_in_training']


def test_eval_subset_is_fixed_by_seed():
    elig = {'s1': [f'a{i}' for i in range(10)], 's2': ['b1', 'b2']}
    a = L3.eval_subset(elig, 4, 0)
    b = L3.eval_subset({'s1': list(reversed(elig['s1'])), 's2': ['b2', 'b1']}, 4, 0)
    assert a == b and len(a['s1']) == 4 and a['s2'] == ['b1', 'b2']


def test_eval_requests_counts():
    tb = {1: ['a', 'b'], 2: ['c'], 3: ['d']}
    assert L3.eval_requests(0, tb) == [(1, 'a', 8), (1, 'b', 8), (2, 'c', 8), (3, 'd', 8)]
    assert L3.eval_requests(2, tb) == [(1, 'a', 4), (1, 'b', 4), (2, 'c', 8), (3, 'd', 8)]
    assert L3.eval_requests(3, tb) == [(1, 'a', 4), (1, 'b', 4), (2, 'c', 4), (3, 'd', 8)]


def test_forgetting_known_answer():
    # two stages of one obligation each; stage-1 obligation solved after stage 1, forgotten after stage 2
    tb = {1: ['a'], 2: ['b']}
    per_t = {1: {'a': {'0': True, '1': False, '2': False, '3': False}, 'b': {str(k): False for k in range(8)}},
             2: {'a': {str(k): False for k in range(4)}, 'b': {str(k): k == 5 for k in range(8)}}}
    a4 = L3.matrix(per_t, tb, 4)
    a8 = L3.matrix(per_t, tb, 8)
    m = L3.metrics(a8, a4, 2)
    assert m['F'] == 1.0 and m['ACC'] == 0.0 and m['BWT'] == -1.0
    assert a8[2][2] == 1.0 and a4[2][2] == 0.0       # pass@8 counts sample 5, pass@4 does not
    lo, hi = L3.bootstrap_F(per_t, tb, 2, n=200, seed=0)
    assert lo == hi == 1.0


# --- order t-2026-12-26-nsdt-fv-g1-seed-fix -------------------------------------------------------------------------
def _rec(i, k, ans, seed, ntok=100):
    return {'id': i, 'k': k, 'answer': ans, 'answer_tokens': ntok, 'answer_seed': seed}


def test_answer_seed_distinct_per_item_and_attempt_and_recorded():
    ids = [f'item{i}' for i in range(884)]
    seeds = {(i, k): L3.answer_seed(0, i, k) for i in ids for k in range(8)}
    assert len(set(seeds.values())) == len(seeds)                      # no collision on N2's 884 x 8
    assert all(0 <= s < 2 ** 31 for s in seeds.values())
    assert L3.answer_seed(0, 'item3', 5) == seeds[('item3', 5)]       # deterministic, so recomputable from the record
    assert L3.answer_seed(1, 'item3', 5) != seeds[('item3', 5)]


def test_repeat_guard_stops_on_shared_seed_as_in_n2():
    recs = [_rec('a', k, 'same proof', 0) for k in range(8)]          # N2: every second request had seed 0
    why, s = L3.repeat_guard(recs)
    assert why and s['shared_seed_pairs'] == 28


def test_repeat_guard_stops_when_different_reasoning_gives_identical_answers():
    recs = [dict(_rec(f'i{n}', k, 'same proof', L3.answer_seed(0, f'i{n}', k)), reasoning_sha=f'r{k}')
            for n in range(10) for k in range(8)]
    why, s = L3.repeat_guard(recs)                                    # 280 long pairs, all identical, reasoning differs
    assert why and s['diff_reasoning_pairs'] == 280 and s['diff_reasoning_identical'] == 280


def test_repeat_guard_counts_but_allows_model_agreement_after_same_reasoning():
    recs = [dict(_rec(f'i{n}', k, 'same proof', L3.answer_seed(0, f'i{n}', k)), reasoning_sha='empty')
            for n in range(10) for k in range(8)]
    why, s = L3.repeat_guard(recs)                                    # distinct seeds, same reasoning: reported, not stopped
    assert why is None and s['same_reasoning_identical'] == 280


def test_repeat_guard_passes_independent_attempts_and_ignores_short_answers():
    recs = [_rec(f'i{n}', k, f'proof {n}.{k}', L3.answer_seed(0, f'i{n}', k)) for n in range(10) for k in range(8)]
    recs += [_rec(f's{n}', k, 'simp', L3.answer_seed(0, f's{n}', k), ntok=3) for n in range(30) for k in range(8)]
    why, s = L3.repeat_guard(recs)
    assert why is None and s['pairs'] == 280 and s['identical'] == 0


def test_gen_uses_per_attempt_answer_seed():
    src = (Path(__file__).resolve().parents[1] / 'c3' / 'c3_gen.py').read_text()
    assert 'reasoning_sha' in src and 'L3.answer_seed(' in src and "e[3]['answer_seed'] = sd" in src and 'L3.repeat_guard(' in src
    assert 'res2 = llm.generate([c[2] for c in conts], sp2,' not in src

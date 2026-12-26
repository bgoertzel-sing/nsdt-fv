"""C3 helpers (order t-2026-12-20-nsdt-fv-c3; plan v0.1 Section 7 and 8.2 C3).

From Ben Goertzel's C3_colab_v2.ipynb cell c3_lib.py: statement bodies, evaluation requests per stage, the a(t, j)
matrix, LA, FWD, ACC, F, BWT and the stage-stratified bootstrap of F (unchanged apart from taking norm_ws locally).
Pod-port additions: the L1 training pool (which wake obligations may be trained on), the U1 evaluation eligibility
(which test obligations may be scored for forgetting), and the fixed seeded per-stage evaluation subset.

Stages are numbered 1..T in stream order; t = 0 is the frozen base.
"""
from __future__ import annotations

import hashlib
import random
import re
from collections import defaultdict

_HEAD = re.compile(r'\b(theorem|lemma)\s+\S+')
CONTAIN_MIN = 40          # as C2's guard: held-out proof texts of at least 40 normalized characters are searched


def norm_ws(s):
    return ' '.join((s or '').split())


def stmt_body(stmt):
    """The statement without attributes, modifiers, keyword and name, whitespace-normalized."""
    s = norm_ws(stmt)
    m = _HEAD.search(s)
    return s[m.end():].strip() if m else s


def training_pool(wake, held, train_text):
    """Rule L1 for the C3 and B6 training data. wake, held: lists of obligations (held = test + benchmark).
    train_text: {wake id: (prompt text of every variant, target)}. A wake obligation is dropped when
      'benchmark_statement_twin': its statement body equals a benchmark task's (notebook: wake twins of benchmark tasks
                                  leave training),
      'test_statement_twin':      its statement body equals a test obligation's (the twin's proof would reach training),
      'held_out_proof_contained': a held-out proof of >= CONTAIN_MIN normalized characters occurs in its prompts or target.
    Returns (kept ids in input order, {dropped id: [reasons]})."""
    bench_b = {stmt_body(o['thm_stmt']) for o in held if o['split'] == 'benchmark'}
    test_b = {stmt_body(o['thm_stmt']) for o in held if o['split'] == 'test'}
    hp = {norm_ws(o['ground_truth_proof']) for o in held}
    hp = [p for p in hp if len(p) >= CONTAIN_MIN]
    keep, drop = [], {}
    for o in wake:
        why = []
        b = stmt_body(o['thm_stmt'])
        if b in bench_b:
            why.append('benchmark_statement_twin')
        if b in test_b:
            why.append('test_statement_twin')
        prompt, target = train_text[o['id']]
        blob = norm_ws(prompt) + ' \x00 ' + norm_ws(target)
        if any(p in blob for p in hp):
            why.append('held_out_proof_contained')
        if why:
            drop[o['id']] = why
        else:
            keep.append(o['id'])
    return keep, drop


def eval_eligible(test, kept_wake):
    """U1: a test obligation is scored for forgetting only if no training example of any stage carries its proof or
    statement: not a statement twin of a kept wake obligation, and its normalized proof (any length) differs from every
    kept wake obligation's. Returns ({test id: True}, {excluded id: [reasons]})."""
    wb = {stmt_body(o['thm_stmt']) for o in kept_wake}
    wp = {norm_ws(o['ground_truth_proof']) for o in kept_wake}
    wid = {o['id'] for o in kept_wake}
    ok, excl = {}, {}
    for o in test:
        why = []
        if o['id'] in wid:
            why.append('id_in_training')
        if stmt_body(o['thm_stmt']) in wb:
            why.append('statement_twin_in_training')
        if norm_ws(o['ground_truth_proof']) in wp:
            why.append('identical_proof_in_training')
        if why:
            excl[o['id']] = why
        else:
            ok[o['id']] = True
    return ok, excl


def eval_subset(eligible_by_stage, n_per_stage, seed):
    """A fixed subset per stage: a seeded random sample of min(n, eligible) ids from the sorted eligible ids, so the
    draw depends only on the ids, n and the seed. Returns {stage: sorted ids}."""
    rng = random.Random(seed)
    out = {}
    for s in eligible_by_stage:                 # stream order
        ids = sorted(eligible_by_stage[s])
        out[s] = sorted(rng.sample(ids, min(n_per_stage, len(ids))))
    return out


def ids_sha256(ids):
    return hashlib.sha256('\n'.join(sorted(ids)).encode()).hexdigest()


# ------------------------------------------------------------------ notebook c3_lib (metrics), unchanged
def eval_requests(t, test_by_stage, n_new=8, n_ret=4):
    """Requests after stage t (t = 0 is the frozen base): retention sets E_j (j < t) with n_ret samples, the stage's own
    set E_t and the next set E_{t+1} (forward transfer) with n_new. The base is evaluated on every set with n_new."""
    T = max(test_by_stage)
    out = []
    for j in sorted(test_by_stage):
        if t == 0:
            n = n_new
        elif j < t:
            n = n_ret
        elif j in (t, t + 1) and j <= T:
            n = n_new
        else:
            continue
        out += [(j, oid, n) for oid in test_by_stage[j]]
    return out


def pass_k(samples, k):
    """samples: {sample index: ok} -> solved within the first k samples."""
    return any(ok for i, ok in samples.items() if int(i) < k)


def matrix(per_t, test_by_stage, k):
    """per_t: {t: {ob_id: {sample index: ok}}} -> a[t][j] = pass@k rate on E_j (only where measured with >= k samples)."""
    a = {}
    for t, res in per_t.items():
        for j, ids in test_by_stage.items():
            got = [res[i] for i in ids if i in res and len(res[i]) >= k]
            if got and len(got) == len([i for i in ids if i in res]):
                a.setdefault(t, {})[j] = sum(pass_k(s, k) for s in got) / len(got)
    return a


def metrics(a8, a4, T):
    """Section 7: LA and FWD at pass@8; ACC, F and BWT at pass@4 (the retention sets are sampled 4 times)."""
    js = list(range(1, T + 1))

    def m(xs):
        xs = [x for x in xs if x is not None]
        return sum(xs) / len(xs) if xs else None
    LA = m([a8.get(j, {}).get(j) for j in js])
    FWD = m([a8.get(j - 1, {}).get(j) for j in js])
    ACC = m([a4.get(T, {}).get(j) for j in js])
    F = m([max([a4[t][j] for t in range(j, T) if j in a4.get(t, {})], default=None) - a4[T][j]
           if T in a4 and j in a4[T] and any(j in a4.get(t, {}) for t in range(j, T)) else None for j in js[:-1]])
    BWT = m([a4[T][j] - a4[j][j] if T in a4 and j in a4[T] and j in a4.get(j, {}) else None for j in js[:-1]])
    LA4 = m([a4.get(j, {}).get(j) for j in js])
    return {'LA': LA, 'FWD': FWD, 'ACC': ACC, 'F': F, 'BWT': BWT, 'LA_at4': LA4}


def bootstrap_F(per_t, test_by_stage, T, n=2000, seed=0):
    """Stage-stratified bootstrap of F (pass@4): obligations of each E_j are resampled, the same draw for every t."""
    rng = random.Random(seed)
    vals = []
    for _ in range(n):
        tbs = {j: [rng.choice(ids) for _ in ids] for j, ids in test_by_stage.items() if ids}
        a4 = {}
        for t, res in per_t.items():
            for j, ids in tbs.items():
                got = [res[i] for i in ids if i in res and len(res[i]) >= 4]
                if got and len(got) == len([i for i in ids if i in res]):
                    a4.setdefault(t, {})[j] = sum(pass_k(s, 4) for s in got) / len(got)
        F = metrics({}, a4, T)['F']
        if F is not None:
            vals.append(F)
    vals.sort()
    if not vals:
        return None, None
    return vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]


# --- order t-2026-12-26-nsdt-fv-g1-seed-fix: independent second-request seeds and a repeat guard ---------------------
ANSWER_SEED_SCHEME = 'sha256("<cfg seed>|<item id>|<k>")[:8] as int, mod 2**31'
GUARD_MIN_TOKENS = 64        # only answers this long count: a short proof can repeat by chance
GUARD_MAX_SHARE = 0.5        # stop if more than half of such same-item pairs are identical despite distinct seeds
GUARD_MIN_PAIRS = 200        # ... once at least this many pairs have been seen


def answer_seed(base_seed, item_id, k):
    """The recorded seed of attempt k's second request (answer) on item `item_id`: distinct per item and attempt."""
    h = hashlib.sha256(f'{base_seed}|{item_id}|{k}'.encode()).hexdigest()
    return int(h[:8], 16) % (2 ** 31)


def reasoning_key(r):
    """What identifies an attempt's reasoning: its sha256 when recorded (g1-seed-fix runs), else N2's signature."""
    return r.get('reasoning_sha') or (r.get('reasoning_chars'), r.get('think_tokens'), r.get('forced'))


def repeat_stats(recs, min_tokens=GUARD_MIN_TOKENS):
    """Same-item attempt pairs whose answers both have >= min_tokens tokens, split by whether the two attempts share
    their reasoning; identical answers in each part; and same-item pairs sharing a second-request seed (0 after the fix)."""
    by = defaultdict(list)
    for r in recs:
        by[r['id']].append(r)
    s = dict(pairs=0, identical=0, same_reasoning_pairs=0, same_reasoning_identical=0, diff_reasoning_pairs=0,
             diff_reasoning_identical=0, shared_seed_pairs=0)
    for rs in by.values():
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                a, b = rs[i], rs[j]
                if a.get('answer_seed') is not None and a.get('answer_seed') == b.get('answer_seed'):
                    s['shared_seed_pairs'] += 1
                if a.get('answer_tokens', 0) < min_tokens or b.get('answer_tokens', 0) < min_tokens:
                    continue
                same_r = reasoning_key(a) == reasoning_key(b)
                eq = a['answer'] == b['answer']
                s['pairs'] += 1
                s['identical'] += eq
                part = 'same_reasoning' if same_r else 'diff_reasoning'
                s[part + '_pairs'] += 1
                s[part + '_identical'] += eq
    return s


def repeat_guard(recs, max_share=GUARD_MAX_SHARE, min_pairs=GUARD_MIN_PAIRS, min_tokens=GUARD_MIN_TOKENS):
    """None if the repetition is explained, else the reason to stop. Stops when two attempts on one item share a
    second-request seed (N2's fault), or when, among >= min_pairs long-answer pairs with DIFFERENT reasoning, more than
    max_share have identical answers (neither reasoning nor seed explains that). Identical answers after identical
    reasoning with distinct seeds are counted, not stopped on: that is the model's own agreement, which the order
    (Acceptance 4) wants measured and reported."""
    s = repeat_stats(recs, min_tokens)
    if s['shared_seed_pairs']:
        return f"{s['shared_seed_pairs']} same-item attempt pairs share a second-request seed", s
    if s['diff_reasoning_pairs'] >= min_pairs and s['diff_reasoning_identical'] > max_share * s['diff_reasoning_pairs']:
        return (f"{s['diff_reasoning_identical']} of {s['diff_reasoning_pairs']} long-answer pairs with different "
                f"reasoning have identical answers (> {max_share:.0%})", s)
    return None, s

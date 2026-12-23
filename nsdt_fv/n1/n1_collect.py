#!/usr/bin/env python3
"""N1 collection (pod side): manifest, counts, rule L1 guard with injected leaks, the seeded provability sample,
and the N2/N3 item sets. Reads the extraction rows (n1_finer.py extract), C1's obligations and C3's prep files.

  n1_collect.py manifest --extract DIR --out DIR      manifest + counts + guard + recheck sample (jobs with text
                                                      stay on the pod: OUT/recheck_jobs.jsonl)
  n1_collect.py recheck  --recheck DIR --out DIR      summary of the seeded-200 recheck
  n1_collect.py sets     --out DIR --cap C            N2/N3 item sets (ids) from the manifest

Definitions:
  eligible finer obligation = a candidate whose ground-truth piece compiled ('pass'), after de-duplication: one
      item per (snapshot, statement key); a statement that occurs in a test item and in a wake item stays test only.
  trivial = closed by the plan's baseline tactic list (section 7) within 30 s.
  whole obligations = C1's stream obligations as C3 used them: wake = C3's training pool (prep/pool.json drops),
      test = C1's test obligations minus the 30 whose proof is identical to a training proof (C3 eval exclusions).
Rule L1 (plan 5.4) on the new set: training items are wake whole obligations and eligible wake finer items. Held
out: proofs of test and benchmark obligations and every piece of a test proof, and the statements of test items.
A training item is dropped (and counted) if its statement key equals a held-out statement key, or its text
(statement + proof) contains a held-out proof or a distinctive held-out piece (>= MIN_PIECE characters after
whitespace normalisation; shorter pieces such as 'simp' or 'omega' occur in many unrelated proofs and cannot identify
a leak, so for them only the statement check applies). The guard is then re-run on the kept set (must raise 0) and on
injected leaks (held-out proofs, distinctive pieces and statements put into real training items; all must raise).
"""
import argparse
import gzip
import hashlib
import json
import os
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

H = Path(os.path.expanduser('~'))
C1 = H / 'c1'
C3P = H / 'c3' / 'run' / 'prep'
MIN_PIECE = 40
SEED = 0


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def strip_proof(p):
    p = p.strip()
    p = re.sub(r'^:=\s*', '', p)
    return norm(p)


def stmt_key_whole(stmt):
    # the statement without the declaration keyword and name
    s = norm(stmt)
    s = re.sub(r'^.*?\b(theorem|lemma)\s+\S+', '', s)
    return sha(norm(s))


def load_rows(d):
    return [json.loads(x) for x in open(Path(d) / 'rows.jsonl') if x.strip()]


def repo_window(snap):
    r, w = snap.split('@')
    return r, w


def manifest(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    obs = [json.loads(x) for x in open(C1 / 'stream' / 'obligations.jsonl') if x.strip()]
    ob = {o['id']: o for o in obs}
    pool = json.loads((C3P / 'pool.json').read_text())
    dropped_wake = set(pool.get('dropped_ids', []))
    es = json.loads((C3P / 'eval_sets.json').read_text())
    excl = set(es['excluded'])          # C3's U1 exclusions: {id: reason}
    # trivial whole obligations: C1's baseline tactic run (check/baseline/rows.jsonl, job 'b:<id>', result 'closed')
    closed_whole = set()
    bp = C1 / 'check' / 'baseline' / 'rows.jsonl'
    if bp.exists():
        for x in open(bp):
            if x.strip():
                r = json.loads(x)
                if r.get('result') == 'closed':
                    closed_whole.add(r['job'][2:])
    for o in obs:
        o['closed_by_baseline_tactics'] = o['id'] in closed_whole
    rows = load_rows(a.extract)
    # a parent interrupted by a restart (no parent_done marker yet) is redone from scratch by the resumed run, so a
    # candidate can appear twice: keep its last row; rows of parents without a marker are dropped
    done_par = {r['parent'] for r in rows if r.get('row') == 'parent_done'}
    last = {}
    for i, r in enumerate(rows):
        if r.get('row') in ('item', 'skip'):
            last[(r['parent'], r['kind'], r['index'])] = i
    final = [r for i, r in enumerate(rows) if r.get('row') not in ('item', 'skip') or
             (r['parent'] in done_par and last[(r['parent'], r['kind'], r['index'])] == i)]
    rows = final
    items = [r for r in rows if r.get('row') == 'item']
    skips = [r for r in rows if r.get('row') == 'skip']
    parents = [r for r in rows if r.get('row') == 'parent_done']
    # --- counts per repository, window, kind, split
    cnt = defaultdict(Counter)
    for r in items:
        rp, w = repo_window(r['snapshot'])
        cnt[(rp, w, r['kind'], r['split'])]['candidates'] += 1
        cnt[(rp, w, r['kind'], r['split'])]['compiled' if r['result'] == 'pass' else 'not_compiled'] += 1
        if r['result'] == 'pass' and (r.get('baseline') or {}).get('closed_by'):
            cnt[(rp, w, r['kind'], r['split'])]['trivial'] += 1
    for r in skips:
        rp, w = repo_window(r['snapshot'])
        cnt[(rp, w, r['kind'], r['split'])]['candidates'] += 1
        cnt[(rp, w, r['kind'], r['split'])]['skipped'] += 1
    skip_causes = Counter((r['kind'], r['skip']) for r in skips)
    fail_causes = Counter((r['kind'], r.get('result') if r['result'] != 'fail' else r.get('cause')) for r in items
                          if r['result'] != 'pass')
    parent_results = Counter(r.get('result') for r in parents)
    # --- eligible finer items, de-duplicated
    passing = sorted([r for r in items if r['result'] == 'pass'], key=lambda r: (r['split'] != 'test', r['id']))
    seen, elig, dups = {}, [], Counter()
    for r in passing:
        k = (r['snapshot'], r['stmt_key_sha'])
        if k in seen:
            dups['same_split' if seen[k] == r['split'] else 'wake_dropped_for_test'] += 1
            continue
        seen[k] = r['split']
        elig.append(r)
    # --- whole obligations as C3 used them
    whole_wake = [o for o in obs if o['split'] == 'wake' and o['id'] not in dropped_wake]
    whole_test = [o for o in obs if o['split'] == 'test' and o['id'] not in excl]
    bench = [o for o in obs if o['split'] == 'benchmark']
    # --- rule L1 guard
    held_proofs = [strip_proof(o['ground_truth_proof']) for o in obs if o['split'] in ('test', 'benchmark')
                   and o.get('ground_truth_proof')]
    held_proofs = [p for p in held_proofs if len(p) >= MIN_PIECE]
    test_fin = [r for r in elig if r['split'] == 'test']
    all_test_pieces = [norm(r['piece']) for r in items if r['split'] == 'test']   # every piece, compiled or not
    held_pieces = sorted({p for p in all_test_pieces if len(p) >= MIN_PIECE})
    short_pieces = sum(1 for p in set(all_test_pieces) if len(p) < MIN_PIECE)
    held_keys = {r['stmt_key_sha'] for r in items if r['split'] == 'test' and 'stmt_key_sha' in r}
    held_keys |= {stmt_key_whole(o['thm_stmt']) for o in obs if o['split'] in ('test', 'benchmark')}
    needles = sorted(set(held_proofs) | set(held_pieces), key=len)

    def text_of_train(x):
        if 'piece' in x:
            return x['statement'] + '\n' + x['piece'], x['stmt_key_sha']
        return x['thm_stmt'] + '\n' + x['ground_truth_proof'], stmt_key_whole(x['thm_stmt'])

    def raises(text, key):
        if key in held_keys:
            return 'statement'
        t = norm(text)
        for nd in needles:
            if nd in t:
                return 'contains_held_out'
        return None

    train = [('whole', o) for o in whole_wake] + [('finer', r) for r in elig if r['split'] == 'wake']
    dropped = Counter()
    kept = []
    for kind, x in train:
        txt, key = text_of_train(x)
        why = raises(txt, key)
        if why:
            dropped[(kind, why)] += 1
        else:
            kept.append((kind, x))
    # re-run on the kept set, and injected leaks
    rerun = sum(1 for kind, x in kept if raises(*text_of_train(x)))
    rng = random.Random(SEED)
    inj = Counter()
    hosts = [x for _, x in kept]
    for typ, pool_ in (('held_out_proof', held_proofs), ('distinctive_test_piece', held_pieces)):
        for nd in rng.sample(pool_, min(200, len(pool_))):
            h = rng.choice(hosts)
            txt, key = text_of_train(h)
            inj[(typ, 'raised' if raises(txt + '\n  ' + nd, key) else 'missed')] += 1
    tkeys = sorted({r['stmt_key_sha'] for r in test_fin})
    for k in rng.sample(tkeys, min(200, len(tkeys))):
        h = rng.choice(hosts)
        txt, _ = text_of_train(h)
        inj[('test_statement', 'raised' if raises(txt, k) else 'missed')] += 1
    train_ids = {x['id'] for _, x in kept}
    test_ids = {o['id'] for o in whole_test} | {r['id'] for r in test_fin}
    parent_of_train_fin = {x['parent'] for k, x in kept if k == 'finer'}
    guard = {'min_piece_chars': MIN_PIECE, 'training_items_checked': len(train),
             'dropped': {f'{k}:{w}': n for (k, w), n in sorted(dropped.items())},
             'kept': len(kept), 'kept_by_kind': dict(Counter(k for k, _ in kept)),
             'rerun_on_kept_raised': rerun, 'held_out_proofs': len(held_proofs),
             'held_out_distinctive_pieces': len(held_pieces), 'held_out_short_pieces_statement_check_only': short_pieces,
             'held_out_statement_keys': len(held_keys),
             'injected': {f'{t}:{r}': n for (t, r), n in sorted(inj.items())},
             'train_ids_in_test': len(train_ids & test_ids),
             'train_finer_from_test_parent': sum(1 for p in parent_of_train_fin if ob.get(p, {}).get('split') != 'wake'),
             'benchmark_obligations': len(bench)}
    drop_ids = set()
    for kind, x in train:
        if x['id'] not in train_ids and kind == 'finer':
            drop_ids.add(x['id'])
    # --- manifest (no text)
    man = []
    for o in whole_wake + whole_test:
        man.append({'id': o['id'], 'parent': o['id'], 'stage': o['snapshot_id'], 'split': o['split'], 'kind': 'whole',
                    'stmt_sha': sha(o['thm_stmt']), 'proof_sha': sha(o['ground_truth_proof']),
                    'trivial': bool(o.get('closed_by_baseline_tactics')), 'eligible': True,
                    'l1_kept': o['split'] == 'test' or o['id'] in train_ids})
    for r in items:
        e = r in elig
        man.append({'id': r['id'], 'parent': r['parent'], 'stage': r['snapshot'], 'split': r['split'], 'kind': r['kind'],
                    'stmt_sha': sha(r['statement']), 'piece_sha': sha(r['piece']), 'stmt_key_sha': r['stmt_key_sha'],
                    'result': r['result'], 'cause': r.get('cause'), 'telescope': r.get('telescope', False),
                    'closed_by': (r.get('baseline') or {}).get('closed_by'),
                    'trivial': bool((r.get('baseline') or {}).get('closed_by')), 'eligible': e,
                    'l1_kept': (r['split'] == 'test') if e and r['split'] == 'test' else (r['id'] in train_ids),
                    'piece_chars': len(norm(r['piece']))})
    with gzip.open(out / 'finer_manifest.jsonl.gz', 'wt') as f:
        for m in sorted(man, key=lambda m: m['id']):
            f.write(json.dumps(m, sort_keys=True) + '\n')
    # --- counts table per repository x window x kind (eligible, trivial), both splits
    ctab = []
    for (rp, w, k, sp), c in sorted(cnt.items()):
        el = [m for m in man if m['kind'] == k and m['split'] == sp and m['stage'] == f'{rp}@{w}' and m['eligible']]
        ctab.append({'repo': rp, 'window': w, 'kind': k, 'split': sp, **dict(c), 'eligible': len(el),
                     'eligible_nontrivial': sum(1 for m in el if not m['trivial'])})
    for o_list, sp in ((whole_wake, 'wake'), (whole_test, 'test')):
        by = Counter(o['snapshot_id'] for o in o_list)
        tr = Counter(o['snapshot_id'] for o in o_list if o.get('closed_by_baseline_tactics'))
        for s, n in sorted(by.items()):
            rp, w = repo_window(s)
            ctab.append({'repo': rp, 'window': w, 'kind': 'whole', 'split': sp, 'eligible': n,
                         'eligible_nontrivial': n - tr[s]})
    summ = {'parents': dict(parent_results), 'items': len(items), 'skips': len(skips),
            'skip_causes': {f'{k}:{c}': n for (k, c), n in sorted(skip_causes.items())},
            'not_compiled_causes': {f'{k}:{c}': n for (k, c), n in sorted(fail_causes.items())},
            'compiled': len(passing), 'eligible': len(elig), 'duplicates': dict(dups),
            'eligible_by_split_kind': {f'{s}:{k}': n for (s, k), n in sorted(Counter((r['split'], r['kind'])
                                                                                     for r in elig).items())},
            'trivial_share_eligible': {f'{s}:{k}': round(sum(1 for r in elig if r['split'] == s and r['kind'] == k and
                                                             (r.get('baseline') or {}).get('closed_by')) /
                                                         max(1, sum(1 for r in elig if r['split'] == s and r['kind'] == k)), 4)
                                       for s in ('wake', 'test') for k in ('have', 'branch', 'step')},
            'closed_by': dict(Counter((r.get('baseline') or {}).get('closed_by') for r in elig)),
            'whole': {'wake': len(whole_wake), 'test': len(whole_test), 'benchmark': len(bench)}}
    (out / 'counts.json').write_text(json.dumps({'summary': summ, 'table': ctab}, indent=1))
    (out / 'guard.json').write_text(json.dumps(guard, indent=1))
    # --- seeded provability sample (200 of the eligible finer items, both splits)
    ids = sorted(r['id'] for r in elig)
    samp = sorted(random.Random(SEED).sample(ids, min(200, len(ids))))
    byid = {r['id']: r for r in elig}
    with open(out / 'recheck_jobs.jsonl', 'w') as f:
        for i in samp:
            r = byid[i]
            f.write(json.dumps({'id': i, 'snapshot': r['snapshot'], 'file': r['file'], 'prefix_len': r['prefix_len'],
                                'statement': r['statement'], 'piece': r['piece'], 'proof_kind': r['proof_kind']},
                               ensure_ascii=False) + '\n')
    (out / 'recheck_sample.json').write_text(json.dumps({'seed': SEED, 'method': 'random.Random(0).sample(sorted '
                                                         'eligible finer ids, 200)', 'ids': samp}, indent=1))
    print(json.dumps({'summary': summ, 'guard': guard}, indent=1)[:6000])


def recheck(a):
    rows = load_rows(a.recheck)
    out = Path(a.out)
    c = Counter(r['result'] for r in rows)
    fails = [{'id': r['id'], 'result': r['result'], 'cause': r.get('cause'), 'error': (r.get('error') or '')[:200]}
             for r in rows if r['result'] != 'pass']
    s = {'n': len(rows), 'results': dict(c), 'pass_rate': round(c.get('pass', 0) / max(1, len(rows)), 4),
         'failures': fails}
    (out / 'recheck_summary.json').write_text(json.dumps(s, indent=1))
    print(json.dumps(s, indent=1)[:3000])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['manifest', 'recheck'])
    ap.add_argument('--extract', default='')
    ap.add_argument('--recheck', default='')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    {'manifest': manifest, 'recheck': recheck}[a.mode](a)


if __name__ == '__main__':
    main()

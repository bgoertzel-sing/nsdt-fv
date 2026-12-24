#!/usr/bin/env python3
"""N2 lean-mlir prep (new; the set rule follows nsdt_fv/n1/n1_sets.py and docs/N_PLAN.md section 4): the N3 lean-mlir
sets, frozen after a known-answer canary (pod side; ids, hashes and counts only in the outputs).

  lm_sets.py prepare --manifest M --out DIR   candidate sets + canary jobs
  lm_sets.py freeze  --out DIR                checks the canary results, then writes DIR/n3_leanmlir_sets.json

Per lean-mlir stage (lean-mlir@w1, lean-mlir@w2), from the manifest of lm_collect.py (whole and finer items):
  train eligible = wake items kept by rule L1 (whole: C3's pool rule + N1's guard; finer: eligible and kept)
  test eligible  = test items not closed by the baseline tactic list (whole: minus C3's U1 exclusions; finer: eligible)
  sample = random.Random(0).sample(sorted eligible ids, min(n, len)), n = 600 (train) and 150 (test); a fresh
  random.Random(0) per (stage, list); whole and finer pooled. Each list is stored sorted with its sha256 (ids joined
  by newlines, as n1_sets.py). Trivial test items (reported only in N3) are listed with their count and sha256.
Canary (sanity gate 1): 50 items, random.Random(0).sample of the sorted union of the four sampled lists, re-checked in
fresh processes through the production checkers: whole items with c1_check.py's t7 job (statement + ground-truth proof
after the file prefix), finer items with n1_finer.py recheck. Each item twice: ground truth (must pass, no sorry) and
the proof replaced by sorry (must not count as solved: 'sorry' result or sorry warning). freeze refuses to write the
sets unless every canary row is as expected.
"""
import argparse
import gzip
import hashlib
import json
import os
import random
from pathlib import Path

C1 = Path(os.environ.get('C1', os.path.expanduser('~/n2/lm')))
STAGES = ['lean-mlir@w1', 'lean-mlir@w2']
N_TRAIN, N_TEST, N_CANARY, SEED = 600, 150, 50, 0


def h(ids):
    return hashlib.sha256('\n'.join(ids).encode()).hexdigest()


def prepare(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    man = [json.loads(x) for x in gzip.open(a.manifest, 'rt') if x.strip()]
    pools = {s: {'train': [], 'test': [], 'test_trivial': []} for s in STAGES}
    for m in man:
        if not m['eligible'] or m['stage'] not in pools:
            continue
        if m['split'] == 'wake' and m['l1_kept']:
            pools[m['stage']]['train'].append(m['id'])
        elif m['split'] == 'test':
            pools[m['stage']]['test_trivial' if m['trivial'] else 'test'].append(m['id'])
    kind = {m['id']: m['kind'] for m in man}
    cand = {'stages': STAGES, 'seed': SEED, 'n_train': N_TRAIN, 'n_test': N_TEST, 'sets': {}}
    union = []
    for s in STAGES:
        for name, n in (('train', N_TRAIN), ('test', N_TEST)):
            pool = sorted(set(pools[s][name]))
            samp = sorted(random.Random(SEED).sample(pool, min(n, len(pool))))
            union += samp
            cand['sets'][f'{s}:{name}'] = {
                'eligible_n': len(pool), 'eligible_sha256': h(pool), 'n': len(samp), 'sha256': h(samp),
                'by_kind': {k: sum(1 for i in samp if kind[i] == k) for k in ('whole', 'have', 'branch', 'step')},
                'eligible_by_kind': {k: sum(1 for i in pool if kind[i] == k) for k in ('whole', 'have', 'branch', 'step')},
                'parents': len({i.split('#')[0] for i in samp}), 'ids': samp}
        triv = sorted(set(pools[s]['test_trivial']))
        cand['sets'][f'{s}:test_trivial'] = {'eligible_n': len(triv), 'n': len(triv), 'sha256': h(triv),
                                             'note': 'reported only (all trivial eligible test items, not sampled)',
                                             'ids': triv}
    (out / 'candidate_sets.json').write_text(json.dumps(cand, indent=1))
    # canary jobs
    can = sorted(random.Random(SEED).sample(sorted(set(union)), min(N_CANARY, len(set(union)))))
    obs = {}
    for x in open(C1 / 'stream' / 'obligations.jsonl'):
        if x.strip():
            o = json.loads(x)
            obs[o['id']] = o
    fin = {}
    for x in open(C1 / 'finer' / 'rows.jsonl'):
        if x.strip():
            r = json.loads(x)
            if r.get('row') == 'item' and r['id'] in can:
                fin[r['id']] = r
    wj, fg, fs = [], [], []
    for i in can:
        if kind[i] == 'whole':
            o = obs[i]
            base = {'kind': 't7', 'snapshot': o['snapshot_id'], 'file': o['file'], 'prefix_len': o['prefix_len'],
                    'decl_end': o.get('decl_end'), 'statement': o['thm_stmt']}
            wj.append(dict(base, job='canary_gt:' + i, proof=o['ground_truth_proof']))
            wj.append(dict(base, job='canary_sorry:' + i, proof=':= by sorry'))
        else:
            r = fin[i]
            base = {'id': i, 'snapshot': r['snapshot'], 'file': r['file'], 'prefix_len': r['prefix_len'],
                    'statement': r['statement']}
            fg.append(dict(base, piece=r['piece'], proof_kind=r['proof_kind']))
            fs.append(dict(base, piece='  sorry', proof_kind='tactic'))
    for name, rows in (('canary_whole_jobs.jsonl', wj), ('canary_finer_gt.jsonl', fg), ('canary_finer_sorry.jsonl', fs)):
        with open(C1 / 'jobs' / name, 'w') as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
    (out / 'canary_sample.json').write_text(json.dumps({
        'seed': SEED, 'n': len(can), 'method': 'random.Random(0).sample(sorted union of the four sampled lists, 50)',
        'whole': sum(1 for i in can if kind[i] == 'whole'), 'finer': sum(1 for i in can if kind[i] != 'whole'),
        'ids': can}, indent=1))
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != 'ids'} for k, v in cand['sets'].items()}, indent=1))
    print('canary', len(can), 'whole jobs', len(wj), 'finer', len(fg))


def rows(p):
    return [json.loads(x) for x in open(p) if x.strip()] if Path(p).exists() else []


def freeze(a):
    out = Path(a.out)
    cand = json.loads((out / 'candidate_sets.json').read_text())
    cs = json.loads((out / 'canary_sample.json').read_text())
    w = {r['job']: r for r in rows(C1 / 'check' / 'canary_whole' / 'rows.jsonl')}
    g = {r['id']: r for r in rows(C1 / 'check' / 'canary_finer_gt' / 'rows.jsonl')}
    s = {r['id']: r for r in rows(C1 / 'check' / 'canary_finer_sorry' / 'rows.jsonl')}
    res, bad = [], []
    for i in cs['ids']:
        if ('canary_gt:' + i) in w or ('canary_sorry:' + i) in w:
            gt, so = w.get('canary_gt:' + i), w.get('canary_sorry:' + i)
            gok = bool(gt) and gt.get('result') == 'pass' and not gt.get('sorry')
            sok = bool(so) and (so.get('result') != 'pass' or bool(so.get('sorry')))
            res.append({'id': i, 'kind': 'whole', 'gt': gt and gt.get('result'), 'gt_sorry': gt and gt.get('sorry'),
                        'sorry_variant': so and so.get('result'), 'sorry_flag': so and so.get('sorry'), 'ok': gok and sok})
        else:
            gt, so = g.get(i), s.get(i)
            gok = bool(gt) and gt.get('result') == 'pass'
            sok = bool(so) and so.get('result') != 'pass'
            res.append({'id': i, 'kind': 'finer', 'gt': gt and gt.get('result'), 'sorry_variant': so and so.get('result'),
                        'ok': gok and sok})
        if not res[-1]['ok']:
            bad.append(res[-1])
    summ = {'n': len(res), 'ok': sum(1 for r in res if r['ok']), 'failures': bad,
            'gt_pass': sum(1 for r in res if r['gt'] == 'pass'),
            'sorry_rejected': sum(1 for r in res if (r['kind'] == 'finer' and r['sorry_variant'] not in (None, 'pass'))
                                  or (r['kind'] == 'whole' and (r.get('sorry_flag') or r['sorry_variant'] not in (None, 'pass'))))}
    (out / 'canary_result.json').write_text(json.dumps({'summary': summ, 'rows': res}, indent=1))
    print(json.dumps(summ, indent=1))
    if summ['ok'] != summ['n'] or summ['n'] == 0:
        print('canary failed: sets NOT frozen')
        raise SystemExit(2)
    # structural checks before freezing
    for st in STAGES:
        tr, te = set(cand['sets'][f'{st}:train']['ids']), set(cand['sets'][f'{st}:test']['ids'])
        assert not tr & te, 'train/test overlap'
        assert len(tr) == cand['sets'][f'{st}:train']['n'] and len(te) == cand['sets'][f'{st}:test']['n']
        assert h(sorted(tr)) == cand['sets'][f'{st}:train']['sha256']
    froz = dict(cand, frozen=True, canary={'n': summ['n'], 'ok': summ['ok']},
                method='per stage: random.Random(0).sample(sorted eligible ids, min(n, eligible)); whole and finer pooled; '
                       'train = L1-kept wake whole + wake finer; test = non-trivial test whole (minus U1) + test finer; '
                       'sha256 over the sorted ids joined by newlines')
    (out / 'n3_leanmlir_sets.json').write_text(json.dumps(froz, indent=1))
    print(json.dumps({k: (v['n'], v['sha256']) for k, v in froz['sets'].items()}, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['prepare', 'freeze'])
    ap.add_argument('--manifest', default=str(C1 / 'commit' / 'n1' / 'finer_manifest.jsonl.gz'))
    ap.add_argument('--out', default=str(C1 / 'commit' / 'sets'))
    a = ap.parse_args()
    {'prepare': prepare, 'freeze': freeze}[a.mode](a)


if __name__ == '__main__':
    main()

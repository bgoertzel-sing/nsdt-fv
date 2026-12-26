#!/usr/bin/env python3
"""N4B: freeze the pilot's item sets and generation order (pod side), after the CPU checks and before any generation or
training. Rules (N1/N2/N3's, fixed before any model output of N4B exists):
  trivial  = a test item closed by the plan's baseline tactic list within 30 s (check/base rows 'b:<id>', 'closed');
             set apart as a stratum, generated in every row, never in the gain figures
  excluded = a test item whose whitespace-normalised ground-truth proof equals a training item's proof (either stage);
             C3's U1 rule; generated, never in the figures
  gate     = the other test items of the stage
Generation order: every test item of both stages (trivial and excluded included), random.Random(20261226).shuffle of
the sorted ids; one prompt file for every row. Writes ~/n4b/sets.json, ~/n4b/prep/gen_order.jsonl.gz, ~/n4b/canary.json
and ~/n4b/sets_public.json (ids as sha256[:16] only, for the repository), done marker ~/n4b/done/sets.
"""
import gzip
import hashlib
import json
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path

HOME = Path(os.path.expanduser('~'))
N4B = Path(os.environ.get('N4B', HOME / 'n4b'))
sys.path.insert(0, str(HOME / 'c3' / 'bin'))
import c2_lib as L2  # noqa: E402

STAGES = ('lean4lean@n4b', 'FLT@n4b')
SEED = 20261226
STD_AXIOMS = {'propext', 'Classical.choice', 'Quot.sound'}


def h16(s):
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def ax_pub(names):
    """standard axioms by name, any other axiom as 'ax:' + sha256(name)[:16] (no repository identifiers committed)"""
    return sorted(a if a in STD_AXIOMS else 'ax:' + h16(a) for a in names)


def rows(p):
    out = {}
    for l in open(p):
        if l.strip():
            r = json.loads(l)
            out[r['job']] = r
    return out


def main():
    obs = [json.loads(l) for l in open(N4B / 'stream' / 'obligations.jsonl')]
    test = [o for o in obs if o['split'] == 'test']
    wake = [o for o in obs if o['split'] == 'wake']
    base = rows(N4B / 'check' / 'base' / 'rows.jsonl')
    gt = rows(N4B / 'check' / 'gt' / 'rows.jsonl')
    norm = L2.X.norm_ws
    train_proofs = {norm(o['ground_truth_proof']) for o in wake}
    sets = {'gate': {s: [] for s in STAGES}, 'trivial': {s: [] for s in STAGES}, 'excluded': {s: [] for s in STAGES}}
    missing_base = [o['id'] for o in test if 'b:' + o['id'] not in base]
    assert not missing_base, ('baseline rows missing', len(missing_base))
    for o in sorted(test, key=lambda o: o['id']):
        s = o['snapshot_id']
        if base['b:' + o['id']]['result'] == 'closed':
            sets['trivial'][s].append(o['id'])
        elif norm(o['ground_truth_proof']) in train_proofs:
            sets['excluded'][s].append(o['id'])
        else:
            sets['gate'][s].append(o['id'])
    order = sorted(o['id'] for o in test)
    random.Random(SEED).shuffle(order)
    recs = {json.loads(l)['id']: l for l in gzip.open(N4B / 'prep' / 'test_curated.jsonl.gz', 'rt')}
    assert sorted(recs) == sorted(order)
    tmp = N4B / 'prep' / 'gen_order.jsonl.gz.tmp'
    with gzip.open(tmp, 'wt') as f:
        f.write(''.join(recs[i] if recs[i].endswith('\n') else recs[i] + '\n' for i in order))
    os.replace(tmp, N4B / 'prep' / 'gen_order.jsonl.gz')

    # canary summary (N2/N3's reading: pass = no error and no sorry warning; strict = pass and standard axioms only)
    can = Counter()
    gt_fail = []
    for j, r in gt.items():
        kind, i = j.split('|', 1)
        ok = r.get('result') == 'pass' and not r.get('sorry')
        strict = ok and r.get('axioms') is not None and set(r['axioms']) <= STD_AXIOMS
        stg = i.split(':', 1)[0]
        can[f'{kind}:{stg}:{"pass" if ok else "not_pass"}'] += 1
        can[f'{kind}:{stg}:{"strict" if strict else "not_strict"}'] += 1
        if kind in ('gt', 'gtw') and not strict:
            gt_fail.append({'id_h16': h16(i), 'stage': stg, 'split': 'test' if kind == 'gt' else 'wake',
                            'result': r.get('result'), 'sorry': r.get('sorry'), 'axioms': r.get('axioms'),
                            'axioms_error': r.get('axioms_error'), 'error_head': (r.get('error') or r.get('note') or '')[:160]})
    bc = Counter()
    for j, r in base.items():
        if j.startswith('canary'):
            bc[f"{j.split(':')[0]}:{r['result']}"] += 1
        else:
            bc[f"baseline:{j[2:].split(':', 1)[0]}:{r['result']}"] += 1
    canary = {'gt_counts': dict(sorted(can.items())), 'baseline_counts': dict(sorted(bc.items())),
              'gt_not_strict': gt_fail,
              'negatives_passed': sum(v for k, v in can.items() if k.startswith('neg_') and k.endswith(':pass')),
              'aux_gt_not_pass': sum(v for k, v in can.items() if k.startswith('aux_gt') and k.endswith(':not_pass')),
              'canary_true_closed': bc.get('canary_true:closed', 0), 'canary_false_closed': bc.get('canary_false:closed', 0)}
    (N4B / 'canary.json').write_text(json.dumps(canary, indent=1))
    d = {'stages': list(STAGES), 'seed': SEED, 'sets': sets, 'generation_order': order,
         'counts': {k: {s: len(v) for s, v in d.items()} for k, d in sets.items()},
         'frozen_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    (N4B / 'sets.json').write_text(json.dumps(d, indent=1))
    gt_status = {i: ('strict' if (gt.get(f'gt|{i}', {}).get('result') == 'pass' and not gt[f'gt|{i}'].get('sorry') and
                                  gt[f'gt|{i}'].get('axioms') is not None and set(gt[f'gt|{i}']['axioms']) <= STD_AXIOMS)
                     else 'not_strict') for i in order}
    pub = {'stages': list(STAGES), 'seed': SEED, 'id_hash': 'sha256(id)[:16]; id = <repo>@n4b:<declaration name>',
           'items': [{'h': h16(i), 'stage': i.split(':', 1)[0], 'set': next(k for k in sets if i in sets[k][i.split(':', 1)[0]]),
                      'gt': gt_status[i], 'gt_result': gt.get(f'gt|{i}', {}).get('result'),
                      'gt_axioms': ax_pub(gt[f'gt|{i}']['axioms']) if (gt.get(f'gt|{i}', {}).get('result') == 'pass' and
                                   not gt[f'gt|{i}'].get('sorry') and gt[f'gt|{i}'].get('axioms') is not None) else None,
                      'gen_pos': n} for n, i in enumerate(order)],
           'n_train': {s: sum(1 for o in wake if o['snapshot_id'] == s) for s in STAGES},
           'counts': d['counts'], 'frozen_utc': d['frozen_utc'],
           'gen_order_sha256': hashlib.sha256((N4B / 'prep' / 'gen_order.jsonl.gz').read_bytes()).hexdigest(),
           'sets_json_sha256': hashlib.sha256((N4B / 'sets.json').read_bytes()).hexdigest()}
    assert len({x['h'] for x in pub['items']}) == len(order), 'id hash collision'
    (N4B / 'sets_public.json').write_text(json.dumps(pub, indent=1))
    (N4B / 'done' / 'sets').write_text(d['frozen_utc'])
    print(json.dumps({'counts': d['counts'], 'canary': {k: v for k, v in canary.items() if k != 'gt_not_strict'},
                      'gt_not_strict': len(gt_fail)}, indent=1))


if __name__ == '__main__':
    main()


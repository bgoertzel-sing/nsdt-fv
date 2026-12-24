#!/usr/bin/env python3
"""N2 (order t-2026-12-23-nsdt-fv-n2-g1-retry): the N2 item sets, amended before any N2 training.

  python3 nsdt_fv/n2/n2_sets.py      -> runs/N2/sets.json

Input: runs/N1/sets.json (N1's ids per set and stage). The only change (docs/N_PLAN.md section 2a, amendment 2):
finer training items whose parent proof is not in the whole training pool (C3's pool after N1's guard, i.e.
train_whole) are excluded; review note 3 of N1 named clean U32.value_lt_of_normalized#step1. Test sets are unchanged.
Also fixes the seeded generation order (amendment 4): all test items of both kinds, trivial strata included, shuffled
with random.Random(ORDER_SEED) over the sorted ids, so any prefix of a generation unit covers every stage.
Amendment 2b: training items on which the L1 guard raised in n2_prep.py's first run (runs/N2/guard_drops.json) are
excluded too. Each list's sha256 is over its ids (sorted) joined by newlines, as in N1.
"""
import hashlib
import json
import random
from pathlib import Path

RUNS = Path(__file__).resolve().parent.parent / 'runs'
ORDER_SEED = 20261223
TEST_SETS = ('test_whole', 'test_finer', 'test_whole_trivial', 'test_finer_trivial')


def h(ids):
    return hashlib.sha256('\n'.join(ids).encode()).hexdigest()


def parent(i):
    return i.split('#')[0]


def main():
    n1 = json.loads((RUNS / 'N1' / 'sets.json').read_text())
    stages = n1['stages']
    sets = {k: {s: list(v) for s, v in d['ids'].items()} for k, d in n1['sets'].items()}
    whole_pool = {i for v in sets['train_whole'].values() for i in v}
    excluded = sorted(i for v in sets['train_finer'].values() for i in v if parent(i) not in whole_pool)
    ex = set(excluded)
    sets['train_finer'] = {s: [i for i in v if i not in ex] for s, v in sets['train_finer'].items()}
    # amendment 2b: training items on which the L1 guard (LeanHoldoutGuard, as C3 ran it) raised in n2_prep.py's first
    # run (runs/N2/guard_drops.json, before any training)
    gp = RUNS / 'N2' / 'guard_drops.json'
    gdrop = sorted(json.loads(gp.read_text())['ids']) if gp.exists() else []
    gd = set(gdrop)
    for k in ('train_whole', 'train_finer'):
        sets[k] = {s: [i for i in v if i not in gd] for s, v in sets[k].items()}
    out = {'stages': stages, 'source': 'runs/N1/sets.json (N1 sets) with N_PLAN section 2a amendment 2',
           'n1_sets_sha256': {k: d['sha256'] for k, d in n1['sets'].items()},
           'excluded_train_finer': {'rule': 'finer training item whose parent proof is not in train_whole '
                                            '(C3 pool after N1 guard drops)', 'n': len(excluded), 'ids': excluded},
           'guard_dropped_train': {'rule': 'L1 guard (LeanHoldoutGuard) raised on the item in n2_prep.py run 1 '
                                           '(runs/N2/guard_drops.json)', 'n': len(gdrop), 'ids': gdrop},
           'sets': {}}
    for name in sorted(sets):
        per = {s: sorted(sets[name].get(s, [])) for s in stages}
        allids = sorted(i for s in stages for i in per[s])
        out['sets'][name] = {'n': len(allids), 'per_stage_n': {s: len(per[s]) for s in stages},
                             'parents': len({parent(i) for i in allids}), 'sha256': h(allids), 'ids': per}
    test_ids = sorted(i for k in TEST_SETS for v in sets[k].values() for i in v)
    order = list(test_ids)
    random.Random(ORDER_SEED).shuffle(order)
    out['generation_order'] = {'seed': ORDER_SEED, 'n': len(order), 'sha256': h(order), 'ids': order}
    (RUNS / 'N2').mkdir(exist_ok=True)
    (RUNS / 'N2' / 'sets.json').write_text(json.dumps(out, indent=1))
    print(json.dumps({'excluded_train_finer': len(excluded), 'guard_dropped_train': len(gdrop),
                      'sets': {k: {kk: vv for kk, vv in v.items() if kk != 'ids'} for k, v in out['sets'].items()},
                      'order_sha256': out['generation_order']['sha256']}, indent=1))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""N1: the N2 and N3 item sets, fixed before any training (ids only), from runs/N1/finer_manifest.jsonl.gz.

  python3 nsdt_fv/n1/n1_sets.py        -> runs/N1/sets.json

N2 (G1 retry) test set: every eligible test obligation of both kinds that the plan's baseline tactic list does not
close (trivial ones of either kind are listed separately and reported as a stratum, never in the gate), no sampling:
  whole  C1's test obligations minus C3's 30 exclusions (identical proof in training); trivial = closed in C1's
         baseline run (runs/C1/baseline_rows.jsonl)
  finer  eligible finer obligations from test proofs
N2 training set (B6): the L1-kept wake obligations of both kinds (whole wake = C3's pool after N1's guard drops;
  finer wake = eligible finer obligations from wake proofs kept by the guard; trivial ones included).
N3 per stage: the same split by stage: eval = test whole + non-trivial test finer of the stage; train = L1-kept wake
  whole + wake finer of the stage.
The id lists are sorted; each list's sha256 is over its ids joined by newlines.
"""
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path

RUNS = Path(__file__).resolve().parent.parent / 'runs' / 'N1'
STAGES = ['capless-lean@w1', 'lean-formal-reasoning-program@w1', 'iris-lean@w1', 'clean@w1', 'capless-lean@w2',
          'lean-formal-reasoning-program@w2', 'iris-lean@w2', 'clean@w2']


def h(ids):
    return hashlib.sha256('\n'.join(ids).encode()).hexdigest()


def main():
    man = [json.loads(x) for x in gzip.open(RUNS / 'finer_manifest.jsonl.gz', 'rt') if x.strip()]
    sets = defaultdict(lambda: defaultdict(list))
    for m in man:
        if not m['eligible']:
            continue
        st = m['stage']
        if m['split'] == 'test':
            if m['kind'] == 'whole':
                sets['test_whole_trivial' if m['trivial'] else 'test_whole'][st].append(m['id'])
            elif m['trivial']:
                sets['test_finer_trivial'][st].append(m['id'])
            else:
                sets['test_finer'][st].append(m['id'])
        elif m['split'] == 'wake' and m['l1_kept']:
            sets['train_whole' if m['kind'] == 'whole' else 'train_finer'][st].append(m['id'])
    out = {'stages': STAGES, 'source': 'runs/N1/finer_manifest.jsonl.gz', 'sampling': 'none (all eligible items)',
           'sets': {}}
    for name, by in sorted(sets.items()):
        per = {s: sorted(by.get(s, [])) for s in STAGES}
        allids = sorted(i for s in STAGES for i in per[s])
        out['sets'][name] = {'n': len(allids), 'per_stage_n': {s: len(per[s]) for s in STAGES},
                             'parents': len({i.split('#')[0] for i in allids}), 'sha256': h(allids), 'ids': per}
    (RUNS / 'sets.json').write_text(json.dumps(out, indent=1))
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != 'ids'} for k, v in out['sets'].items()}, indent=1))


if __name__ == '__main__':
    main()

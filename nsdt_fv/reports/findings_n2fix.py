#!/usr/bin/env python3
"""Counts behind the N2fix figures of FINDINGS_DRAFT.md and the wording corrections in N2fix.md.

  python3 nsdt_fv/reports/findings_n2fix.py   -> nsdt_fv/reports/findings_n2fix.json

Reads only committed files: runs/N2/outcomes.jsonl.gz, runs/N2fix/outcomes.jsonl.gz (per-sample verdicts and candidate
hashes, no text), runs/N2/sets.json, runs/N2fix/pod/gens/*/repeat_guard.json, runs/N2fix/pod/cause_counts_v2.json and
runs/N2fix/extras.json. No new experiment: every figure is a count over outcomes that N2 and N2fix already committed.

'one distinct' follows g1fix_extras.py: the set of candidate hashes ('cand') over the 8 attempts has one element. An
attempt without an extractable candidate has cand null, so an item whose 8 attempts all fail extraction counts as one
distinct answer although no proof was repeated.
"""
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / 'runs'
sets = json.loads((RUNS / 'N2' / 'sets.json').read_text())
stage_of = {i: st for name in ('test_whole', 'test_finer') for st, ids in sets['sets'][name]['ids'].items() for i in ids}
IW2 = 'iris-lean@w2'


def load(tag):
    att = defaultdict(lambda: defaultdict(list))
    for line in gzip.open(RUNS / tag / 'outcomes.jsonl.gz', 'rt'):
        r = json.loads(line)
        att[r['unit']][r['id']].append(r)
    return att


def unit_counts(items):
    one = [i for i, rs in items.items() if len({r.get('cand') for r in rs}) == 1]
    nocand = [i for i in one if all(r.get('cand') is None for r in items[i])]
    iw2 = [r for i, rs in items.items() if stage_of.get(i) == IW2 for r in rs]
    rest = [r for i, rs in items.items() if stage_of.get(i) != IW2 for r in rs]
    return {
        'items': len(items),
        'one_distinct': len(one),
        'one_distinct_no_candidate': len(nocand),
        'one_distinct_no_candidate_iris_lean_w2': sum(stage_of.get(i) == IW2 for i in nocand),
        'one_distinct_repeated_candidate': len(one) - len(nocand),
        'iris_lean_w2': {
            'items': sum(stage_of.get(i) == IW2 for i in items),
            'attempts': len(iw2),
            'extract_ok': sum(r.get('extract') == 'ok' for r in iw2),
            'no_candidate': sum(r.get('extract') != 'ok' for r in iw2),
            'extract_status': dict(Counter(r.get('extract') for r in iw2)),
            'passed': sum(r.get('result') == 'pass' for r in iw2),
        },
        'other_stages_attempts': len(rest),
        'other_stages_no_candidate': sum(r.get('extract') != 'ok' for r in rest),
    }


out = {'N2': {}, 'N2fix': {}}
for tag in ('N2', 'N2fix'):
    for unit, items in load(tag).items():
        out[tag][unit] = unit_counts(items)

out['repeat_guard'] = {}
for unit in ('qwen3-1.7b__B6__curated', 'qwen3-1.7b__B6__retrieved'):
    g = json.loads((RUNS / 'N2fix' / 'pod' / 'gens' / unit / 'repeat_guard.json').read_text())
    out['repeat_guard'][unit] = {'pairs_both_at_least_64_tokens': g['pairs'], 'identical': g['identical'],
                                 'share': round(g['identical'] / g['pairs'], 4), 'shared_seed_pairs': g['shared_seed_pairs']}

cc = json.loads((RUNS / 'N2fix' / 'pod' / 'cause_counts_v2.json').read_text())
ex = json.loads((RUNS / 'N2fix' / 'extras.json').read_text())
arm = {'qwen3-1.7b__B0__curated': 'B0', 'qwen3-1.7b__B1__retrieved': 'B1',
       'qwen3-1.7b__B6__curated': 'B6c', 'qwen3-1.7b__B6__retrieved': 'B6r'}
out['n2_one_answer_two_counts'] = {
    u: {'attempts': c['attempts'], 'stored_raw': c['stored_raw'],
        'answers_one_distinct': c['distinct_answers_hist'].get('1', 0),
        'answers_eight_distinct': c['distinct_answers_hist'].get('8', 0),
        'candidates_one_distinct': ex['N2'][arm[u]]['all']['one_distinct'],
        'candidates_eight_distinct': ex['N2'][arm[u]]['all']['eight_distinct'],
        'candidates_one_distinct_no_candidate': out['N2'][u]['one_distinct_no_candidate']}
    for u, c in cc.items()}

(ROOT / 'reports' / 'findings_n2fix.json').write_text(json.dumps(out, indent=1, sort_keys=True) + '\n')
for tag in ('N2', 'N2fix'):
    for u, c in sorted(out[tag].items()):
        print(tag, u, c['one_distinct'], c['one_distinct_no_candidate'], c['iris_lean_w2']['no_candidate'],
              c['iris_lean_w2']['attempts'], c['other_stages_no_candidate'], c['other_stages_attempts'])
print(json.dumps(out['repeat_guard']))
print(json.dumps(out['n2_one_answer_two_counts']))

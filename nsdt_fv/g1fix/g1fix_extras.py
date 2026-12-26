#!/usr/bin/env python3
"""Order t-2026-12-26-nsdt-fv-g1-seed-fix, acceptance 3/4: pass@1, pass@8 and distinct answers per item, N2 beside N2fix.

  python3 nsdt_fv/g1fix/g1fix_extras.py   -> runs/N2fix/extras.json

Reads only the committed runs/N2/outcomes.jsonl.gz, runs/N2fix/outcomes.jsonl.gz and runs/N2/sets.json; the solved rule
is n2_report.solved_sample (strict). Items: the combined set (test_whole + test_finer), per stage, plus all 884 generated.
pass@1 = mean over items of the share of solved samples; pass@8 = share of items with any solved sample (unweighted,
no bootstrap; G1 itself is n2_report's). Distinct answers = distinct candidate hashes ('cand') per item over k=0..7.
"""
import gzip, json, importlib.util
from collections import defaultdict, Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('n2r', ROOT / 'n2' / 'n2_report.py'); n2r = importlib.util.module_from_spec(spec); spec.loader.exec_module(n2r)
sets = json.loads((ROOT / 'runs' / 'N2' / 'sets.json').read_text())
stage_of = {}
for name in ('test_whole', 'test_finer'):
    for st, ids in sets['sets'][name]['ids'].items():
        for i in ids: stage_of[i] = st
def load(p):
    solved, cand = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(set))
    for l in gzip.open(p, 'rt'):
        r = json.loads(l); u = r['unit']
        solved[u][r['id']].append(n2r.solved_sample(r)); cand[u][r['id']].add(r.get('cand'))
    return solved, cand
def summ(solved, cand, ids):
    ids = [i for i in ids if i in solved]
    if not ids: return None
    p1 = sum(sum(solved[i]) / len(solved[i]) for i in ids) / len(ids)
    p8 = sum(any(solved[i]) for i in ids) / len(ids)
    d = [len(cand[i]) for i in ids]
    return {'items': len(ids), 'pass@1': round(p1, 4), 'pass@8': round(p8, 4), 'distinct_mean': round(sum(d) / len(d), 3),
            'one_distinct': sum(x == 1 for x in d), 'eight_distinct': sum(x == 8 for x in d)}
out = {}
for tag, p in (('N2', ROOT / 'runs' / 'N2' / 'outcomes.jsonl.gz'), ('N2fix', ROOT / 'runs' / 'N2fix' / 'outcomes.jsonl.gz')):
    S, C = load(p); out[tag] = {}
    for arm, u in n2r.ARMS.items():
        e = {'all': summ(S[u], C[u], list(S[u])), 'combined': summ(S[u], C[u], list(stage_of))}
        for st in sets['stages']:
            e['stage:' + st] = summ(S[u], C[u], [i for i, s in stage_of.items() if s == st])
        out[tag][arm] = e
(ROOT / 'runs' / 'N2fix' / 'extras.json').write_text(json.dumps(out, indent=1) + '\n')
for arm in n2r.ARMS:
    for tag in ('N2', 'N2fix'):
        print(tag, arm, 'all', out[tag][arm]['all'], 'comb', out[tag][arm]['combined'])

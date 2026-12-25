#!/usr/bin/env python3
"""N3 simulation input (order t-2026-12-24-nsdt-fv-n3-forgetting, Do 1): per-sample outcomes of C3's B2 cells, without
text, exported on the pod from ~/c3/run (C3's gens and check rows, unchanged since C3's result 1b465b9).

  n3_c3export.py OUT.jsonl.gz      one line per sample of every B2 / base unit in both context modes:
                                   {unit, id, stage, k, cand (C2 cand hash or null), ok}
ok = the fast checker's row says 'pass' without sorry (C3's rule; C3 did not audit axioms).
"""
import gzip
import json
import os
import sys
from pathlib import Path

H = Path(os.path.expanduser('~'))
R = H / 'c3' / 'run'
sys.path.insert(0, str(H / 'c3' / 'bin'))
import c2_lib as L2  # noqa: E402


def rows(u):
    p = R / 'check' / u / 'rows.jsonl'
    out = {}
    if p.exists():
        for line in p.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                out[r['job']] = r
    return out


def main(out):
    es = json.loads((R / 'prep' / 'eval_sets.json').read_text())
    stage_of = {oid: i for i, s in enumerate(es['stages'], 1) for oid in es['test_by_stage'][s]}
    units = []
    for mode in ('curated', 'retrieved'):
        units.append(f'qwen3-1.7b__base__s00__{mode}')
        units += [f'qwen3-1.7b__B2__s{t:02d}__{mode}' for t in range(1, 9)]
    n = 0
    with gzip.open(out + '.tmp', 'wt') as f:
        for u in units:
            rr = rows(u)
            for g in sorted((R / 'gens' / u).glob('chunk_*.jsonl.gz')):
                for line in gzip.open(g, 'rt'):
                    r = json.loads(line)
                    h = L2.cand_hash(r['cand']) if r['cand'] else None
                    row = rr.get(f"{u}|{r['id']}|{h}") if h else None
                    ok = bool(row and row.get('result') == 'pass' and not row.get('sorry'))
                    f.write(json.dumps({'unit': u, 'id': r['id'], 'stage': stage_of.get(r['id']), 'k': r['k'],
                                        'cand': h, 'ok': ok, 'checked': row is not None or h is None}) + '\n')
                    n += 1
    os.replace(out + '.tmp', out)
    print(n)


if __name__ == '__main__':
    main(sys.argv[1])

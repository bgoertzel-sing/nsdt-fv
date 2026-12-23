#!/usr/bin/env python3
"""N1: export C3's per-obligation sample outcomes (pod side) for the N2/N3 size simulations.

For every C3 unit (B2, B2c, the frozen base row; both context modes) and every G1 unit (B0, B1, B6), the outcome of
each sample k of each evaluated obligation, read exactly as c3/c3_report.py reads it (c3_report.unit_data: a sample
passes when the fast checker's row for its candidate says 'pass' without sorry). Output: ids and pass bits only, no
proof or statement text:  {"units": {unit: {obligation_id: "10010000"}}, "stages": [...], "test_by_stage": {...}}
Usage: C3RUN=~/c3/run python3 n1_c3_items.py OUT.json   (G1 units are read from ~/c3/g1 with the same reader)
"""
import json
import os
import sys
from pathlib import Path

H = Path(os.path.expanduser('~'))
sys.path.insert(0, str(H / 'c3' / 'bin'))
import c3_report as CR  # noqa: E402


def bits(res):
    return {oid: ''.join('1' if ks.get(str(k)) else '0' for k in range(len(ks))) for oid, ks in res.items()}


def main():
    out = {'units': {}, 'source': {}}
    es = json.loads((H / 'c3' / 'run' / 'prep' / 'eval_sets.json').read_text())
    out['stages'] = es['stages']
    out['test_by_stage'] = es['test_by_stage']
    for root in ('run', 'g1'):
        CR.R = H / 'c3' / root
        chk = CR.R / 'check'
        for u in sorted(p.name for p in chk.iterdir() if p.is_dir() and p.name != 'gt'):
            if not (CR.R / 'gens' / u).exists():
                continue
            res, info = CR.unit_data(u)
            out['units'][u] = bits(res)
            out['source'][u] = {'root': root, 'samples': info['samples'], 'obligations': info['obligations'],
                                'checks_pending': info['checks_pending']}
    if (H / 'c3' / 'g1' / 'prep').exists():
        for f in sorted((H / 'c3' / 'g1' / 'prep').glob('*.json')):
            if 'test' in f.name or 'sample' in f.name:
                out.setdefault('g1_files', []).append(f.name)
    Path(sys.argv[1]).write_text(json.dumps(out, sort_keys=True))
    print(json.dumps({u: v for u, v in out['source'].items()}, indent=0)[:3000])


if __name__ == '__main__':
    main()

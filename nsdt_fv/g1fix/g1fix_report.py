#!/usr/bin/env python3
"""Order t-2026-12-26-nsdt-fv-g1-seed-fix (docs/N_PLAN.md 2c): G1 again with N2's committed script, unchanged.

  python3 nsdt_fv/g1fix/g1fix_report.py merge <new outcomes.jsonl.gz>   -> runs/N2fix/outcomes.jsonl.gz
      N2's runs/N2/outcomes.jsonl.gz with the two B6 units' rows replaced by the regenerated ones (B0, B1 kept, 2c.4)
  python3 nsdt_fv/g1fix/g1fix_report.py report [n2_report.py args] [--runs DIR]
      runs nsdt_fv/n2/n2_report.py's own main() with its RUNS directory pointed at DIR (default runs/N2fix);
      sets.json is N2's (copied, sha256 checked). With --runs runs/N2 it must reproduce N2's report.json (canary).
"""
import gzip
import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
N2, FIX = ROOT / 'runs' / 'N2', ROOT / 'runs' / 'N2fix'
B6 = {'qwen3-1.7b__B6__curated', 'qwen3-1.7b__B6__retrieved'}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def merge(new):
    FIX.mkdir(parents=True, exist_ok=True)
    keep = [l for l in gzip.open(N2 / 'outcomes.jsonl.gz', 'rt') if json.loads(l)['unit'] not in B6]
    add = [l for l in gzip.open(new, 'rt') if json.loads(l)['unit'] in B6]
    n = {}
    for l in add:
        u = json.loads(l)['unit']
        n[u] = n.get(u, 0) + 1
    assert n == {u: 7072 for u in B6}, n
    with gzip.open(FIX / 'outcomes.jsonl.gz', 'wt') as f:
        f.writelines(keep + add)
    shutil.copy(N2 / 'sets.json', FIX / 'sets.json')
    assert sha(FIX / 'sets.json') == sha(N2 / 'sets.json')
    print(json.dumps({'kept_rows': len(keep), 'new_b6_rows': n}))


def report(args):
    runs = FIX
    if '--runs' in args:
        i = args.index('--runs')
        runs = Path(args[i + 1]).resolve()
        args = args[:i] + args[i + 2:]
    spec = importlib.util.spec_from_file_location('n2_report', ROOT / 'n2' / 'n2_report.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.RUNS = runs
    sys.argv = ['n2_report.py'] + args
    m.main()


if __name__ == '__main__':
    if sys.argv[1] == 'merge':
        merge(sys.argv[2])
    else:
        report(sys.argv[2:])

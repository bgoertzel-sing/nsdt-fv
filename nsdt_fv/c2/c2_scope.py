#!/usr/bin/env python3
"""C2 re-scope (cos note, 2026-12-19): a stratified sample of the test obligations for a budgeted bake-off.

  python c2_scope.py [--n 160] [--seed 0] [--src ~/c2] [--dst ~/c2s]

Proportional allocation over C1's stages (largest remainder, at least 1 per stage), then a seeded random sample of
each stage's test ids (sorted first, so the draw depends only on the ids and the seed). Writes <dst>/prep with the
same files c2_gen.py and c2_units.py read: test_sets.json (test_by_stage restricted, n_test, test_set_sha256 of the
sample, parent hash), test_<mode>.jsonl.gz filtered from <src>/prep, and links to the parent's guard, prompt stats
and env, plus <dst>/check/gt -> <src>/check/gt (the canary, already run on the same checker).
"""
import argparse
import gzip
import hashlib
import json
import os
import random
from pathlib import Path


def allocate(sizes, n):
    tot = sum(sizes.values())
    raw = {s: n * k / tot for s, k in sizes.items()}
    out = {s: max(1, int(v)) for s, v in raw.items()}
    for s in sorted(raw, key=lambda s: -(raw[s] - int(raw[s]))):
        if sum(out.values()) >= n:
            break
        out[s] += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=160)
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--src', default=os.path.expanduser('~/c2'))
    ap.add_argument('--dst', default=os.path.expanduser('~/c2s'))
    a = ap.parse_args()
    src, dst = Path(a.src), Path(a.dst)
    (dst / 'prep').mkdir(parents=True, exist_ok=True)
    ts = json.loads((src / 'prep' / 'test_sets.json').read_text())
    tb = ts['test_by_stage']
    alloc = allocate({s: len(tb[s]) for s in ts['stages']}, a.n)
    rng = random.Random(a.seed)
    sub = {s: sorted(rng.sample(sorted(tb[s]), alloc[s])) for s in ts['stages']}
    ids = sorted(i for v in sub.values() for i in v)
    out = dict(ts, test_by_stage=sub, n_test=len(ids),
               test_set_sha256=hashlib.sha256('\n'.join(ids).encode()).hexdigest(),
               parent_test_set_sha256=ts['test_set_sha256'], parent_n_test=ts['n_test'],
               sample={'n': a.n, 'seed': a.seed, 'allocation': alloc, 'method': 'proportional, largest remainder'})
    (dst / 'prep' / 'test_sets.json').write_text(json.dumps(out, indent=1))
    keep = set(ids)
    for mode in ('curated', 'retrieved'):
        n = 0
        with gzip.open(dst / 'prep' / f'test_{mode}.jsonl.gz', 'wt') as g:
            for line in gzip.open(src / 'prep' / f'test_{mode}.jsonl.gz', 'rt'):
                if json.loads(line)['id'] in keep:
                    g.write(line if line.endswith('\n') else line + '\n')
                    n += 1
        assert n == len(ids), (mode, n, len(ids))
    for f in ('prep/guard.json', 'prep/prompt_stats.json', 'prep/prompt_hashes.json', 'env.json'):
        p, q = src / f, dst / f
        if p.exists() and not q.exists():
            q.parent.mkdir(parents=True, exist_ok=True)
            q.symlink_to(p)
    (dst / 'check').mkdir(exist_ok=True)
    if (src / 'check' / 'gt').exists() and not (dst / 'check' / 'gt').exists():
        (dst / 'check' / 'gt').symlink_to(src / 'check' / 'gt')
    print(json.dumps({'n_test': len(ids), 'allocation': alloc, 'sha256': out['test_set_sha256']}))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""N4B collect (pod side): the run's per-sample outcomes and bookkeeping without any repository text, ids replaced by
sha256(id)[:16] (sets_public.json's 'h'). Uses N3's n3_units.py (N3=~/n4b) for the outcomes. Writes ~/n4b/collect/:
outcomes.jsonl.gz {unit, h, k, finish, n_tokens, extract, cand, result, sorry, axioms, axioms_error, check_s,
prefix_error}, canary.json (non-standard axiom names hashed, canary_pub), sets_public.json, extract.json (no texts), guard.json (ids hashed), unit_times.json,
build_times.csv, train_<unit>.json (training done.json), gen_cfg/*.json, prep_files.sha256.
"""
import glob
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path(os.path.expanduser('~'))
N = HOME / 'n4b'
C = N / 'collect'


def h16(s):
    return hashlib.sha256(s.encode()).hexdigest()[:16]


STD = {'propext', 'Classical.choice', 'Quot.sound'}
ID = re.compile(r'(lean4lean|FLT)@n4b:[^\s"|]+')


def hash_ids(o):
    if isinstance(o, dict):
        return {k: hash_ids(v) for k, v in o.items()}
    if isinstance(o, list):
        return [hash_ids(v) for v in o]
    if isinstance(o, str):
        return ID.sub(lambda m: 'h:' + h16(m.group(0)), o)
    return o


def ax_pub(names):
    """standard axioms by name, any other axiom as 'ax:' + sha256(name)[:16] (n4b_sets.ax_pub); an entry already hashed
    ('ax:' prefix, which no Lean name has) is kept, so hashing twice changes nothing"""
    return sorted(a if (a in STD or a.startswith('ax:')) else 'ax:' + h16(a) for a in names)


def canary_pub(canary):
    """canary.json as written by n4b_sets.py carries raw axiom names in gt_not_strict[*].axioms; hash the non-standard
    ones (review 1). This is the step that produced runs/N4B/pre/canary.json from ~/n4b/canary.json (done inline at the
    time, committed here afterwards; it reproduces that file byte for byte)."""
    out = json.loads(json.dumps(canary))
    for g in out.get('gt_not_strict', []):
        if g.get('axioms') is not None:
            g['axioms'] = ax_pub(g['axioms'])
    return out


def write_canary_pub(src, dst):
    Path(dst).write_text(json.dumps(canary_pub(json.loads(Path(src).read_text())), indent=1))


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--canary':      # n4b_collect_pod.py --canary <raw canary.json> <out>
        write_canary_pub(sys.argv[2], sys.argv[3])
        return
    C.mkdir(exist_ok=True)
    env = dict(os.environ, N3=str(N))
    tmp = N / 'tmp' / 'outc'
    tmp.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(HOME / 'c2' / 'venv' / 'bin' / 'python'), str(N / 'bin' / 'n3_units.py'), 'outcomes', str(tmp)],
                   env=env, check=True)
    with gzip.open(C / 'outcomes.jsonl.gz', 'wt') as f:
        for l in gzip.open(tmp / 'outcomes.jsonl.gz', 'rt'):
            r = json.loads(l)
            r['h'] = h16(r.pop('id'))
            if r.get('axioms') is not None:      # standard axioms by name, others hashed (as sets_public.json)
                r['axioms'] = ax_pub(r['axioms'])
            f.write(json.dumps(r) + '\n')
    write_canary_pub(N / 'canary.json', C / 'canary.json')
    shutil.copy(N / 'sets_public.json', C / 'sets_public.json')
    ex = json.loads((N / 'stream' / 'extract.json').read_text())
    (C / 'extract.json').write_text(json.dumps(hash_ids(ex), indent=1))
    (C / 'guard.json').write_text(json.dumps(hash_ids(json.loads((N / 'prep' / 'guard.json').read_text())), indent=1))
    for p in ('run/unit_times.json', 'build_times.csv', 'prep/prep_files.sha256'):
        if (N / p).exists():
            shutil.copy(N / p, C / Path(p).name)
    (C / 'gen_cfg').mkdir(exist_ok=True)
    for p in glob.glob(str(N / 'run' / 'cfg' / '*.json')):
        shutil.copy(p, C / 'gen_cfg' / Path(p).name)
    for p in glob.glob(str(N / 'run' / 'adapters' / '*' / '*' / 'done.json')):
        q = Path(p)
        shutil.copy(p, C / f'train_{q.parent.parent.name}_{q.parent.name}.json')
    st = json.loads((N / 'prep' / 'guard.json').read_text())
    print(json.dumps({'outcomes': sum(1 for _ in gzip.open(C / 'outcomes.jsonl.gz', 'rt')), 'guard_passes': st['passes']}))


if __name__ == '__main__':
    main()


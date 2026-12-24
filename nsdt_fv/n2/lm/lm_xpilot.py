#!/usr/bin/env python3
"""N2 lean-mlir prep (new, not a copy): pilot of C1's extraction (sanity gate 4) on a seeded sample of the snapshot's
built project modules (random.Random(0), sorted, n = 12): each ntp-toolkit mode with a binary, then the fallback
extractor, run exactly as c1_extract.py runs them ('lake env <binary> <Module>'; 'lake env lean --run
fallback_extract.lean <out> <Module> <all modules>'), one at a time, with the CPU seconds of each call
(RUSAGE_CHILDREN delta). Projects the CPU of the full extraction: mean CPU per module and mode x number of built
modules. Outputs go to $C1/out/<snap>/xpilot/ (not read by the stream). Writes $C1/out/<snap>/xpilot.json.
Usage: lm_xpilot.py <snap> [--n 12]
"""
import argparse
import importlib.util
import json
import os
import random
import resource
import subprocess
import time
from pathlib import Path

C1 = Path(os.environ.get('C1', os.path.expanduser('~/n2/lm')))


def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime + r.ru_stime


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('snap')
    ap.add_argument('--n', type=int, default=12)
    a = ap.parse_args()
    spec = importlib.util.spec_from_file_location('c1x', C1 / 'bin' / 'lm_extract.py')
    c1x = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(c1x)
    d = C1 / 'snap' / a.snap
    out = C1 / 'out' / a.snap / 'xpilot'
    out.mkdir(parents=True, exist_ok=True)
    mods = c1x.project_modules(d)
    samp = sorted(random.Random(0).sample(mods, min(a.n, len(mods))))
    per = {}
    for mode in list(c1x.MODES) + ['fallback']:
        if mode != 'fallback' and not (d / '.ntpbin' / mode).exists():
            per[mode] = {'binary': False}
            continue
        rows = []
        for m in samp:
            c0, t0 = cpu(), time.time()
            if mode == 'fallback':
                cmd = ['lake', 'env', 'lean', '--run', str(C1 / 'bin' / 'fallback_extract.lean'),
                       str(out / f'{m}.fallback.jsonl'), m] + [x for x in mods if x != m]
            else:
                cmd = ['lake', 'env', str(d / '.ntpbin' / mode), m]
            try:
                with open(out / f'{m}.{mode}.jsonl', 'w') as fo:
                    r = subprocess.run(cmd, cwd=d, stdout=fo, stderr=subprocess.DEVNULL, env=c1x.ENV, timeout=1800)
                rc = r.returncode
            except subprocess.TimeoutExpired:
                rc = 'timeout'
            rows.append({'module': m, 'rc': rc, 'cpu_s': round(cpu() - c0, 2), 'wall_s': round(time.time() - t0, 2)})
        cs = [x['cpu_s'] for x in rows]
        per[mode] = {'binary': True, 'mean_cpu_s': round(sum(cs) / len(cs), 2), 'max_cpu_s': max(cs),
                     'rc_nonzero': sum(1 for x in rows if x['rc'] != 0), 'rows': rows}
    tot = sum(v['mean_cpu_s'] for v in per.values() if v.get('binary'))
    res = {'snapshot': a.snap, 'built_modules': len(mods), 'sample': samp, 'per_mode': per,
           'mean_cpu_per_module_all_modes_s': round(tot, 2), 'projected_extract_cpu_s': round(tot * len(mods))}
    (C1 / 'out' / a.snap / 'xpilot.json').write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k not in ('sample', 'per_mode')}), flush=True)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""N2 lean-mlir prep (new, not a copy): pilot of C1's build_all step (sanity gate 4: pilot before long runs).
c1_extract.py first builds every source module of the snapshot ('lake build <all modules>'); for lean-mlir most of
them are outside the default target (about 1,100 generated InstCombine test files at w1). This builds a seeded sample
(random.Random(0), sorted unbuilt source modules, n = 24) with 'lake build', measures CPU seconds (RUSAGE_CHILDREN),
and projects the CPU of building the rest: cpu_per_module * n_unbuilt. Writes $C1/out/<snap>/pilot_build_all.json.
Run under lm_step.py (nice, taskset, LEAN_NUM_THREADS from the environment). Usage: lm_pilot.py <snap> [--n 24]
"""
import argparse
import json
import os
import random
import resource
import subprocess
import sys
import time
from pathlib import Path

C1 = Path(os.environ.get('C1', os.path.expanduser('~/n2/lm')))
sys.path.insert(0, str(C1 / 'bin'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('snap')
    ap.add_argument('--n', type=int, default=24)
    a = ap.parse_args()
    import importlib.util
    spec = importlib.util.spec_from_file_location('c1x', C1 / 'bin' / 'c1_extract.py')
    # c1_extract.py runs nothing at import (main() is guarded); its source_modules() is C1's module list
    c1x = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(c1x)
    d = C1 / 'snap' / a.snap
    out = C1 / 'out' / a.snap
    out.mkdir(parents=True, exist_ok=True)
    cands = c1x.source_modules(d)
    built = set(c1x.project_modules(d))
    unbuilt = sorted(m for m in cands if m not in built)
    samp = sorted(random.Random(0).sample(unbuilt, min(a.n, len(unbuilt))))
    t0 = time.time()
    with open(out / 'pilot_build_all.log', 'w') as f:
        r = subprocess.run(['lake', 'build'] + samp, cwd=d, stdout=f, stderr=subprocess.STDOUT, env=c1x.ENV,
                           timeout=3600)
    ru = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = ru.ru_utime + ru.ru_stime
    built2 = set(c1x.project_modules(d))
    ok = [m for m in samp if m in built2]
    # modules that the sample's imports pulled in are built too; per-module CPU over every newly built module
    newly = len(built2 - built)
    res = {'snapshot': a.snap, 'source_modules': len(cands), 'built_before': len(built), 'unbuilt_before': len(unbuilt),
           'sample_n': len(samp), 'sample_built': len(ok), 'newly_built_total': newly, 'rc': r.returncode,
           'wall_s': round(time.time() - t0, 1), 'cpu_s': round(cpu, 1),
           'cpu_per_new_module_s': round(cpu / max(1, newly), 2),
           'projected_cpu_s_rest': round(cpu / max(1, newly) * max(0, len(unbuilt) - newly), 0),
           'sample_ids': samp}
    (out / 'pilot_build_all.json').write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != 'sample_ids'}), flush=True)


if __name__ == '__main__':
    main()

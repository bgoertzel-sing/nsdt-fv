#!/usr/bin/env python3
"""C0 T5 (pod side): the benchmark tasks' ground-truth proofs compile, checked with VeriSoftBench's own
verify_ground_truth.verify_one through its Lean interface (vsb_local.LocalDockerREPL: Docker helpers mapped to the
pod's filesystem). Resumable: one JSON line per finished task in $OUT/t5_results.jsonl; tasks already there are
skipped; done marker $C0/done/t5.<repos joined by +> when every selected task has a line.
Usage: c0_t5.py <workers> repo1 repo2 ..."""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vsb_local as L   # noqa: E402  (chdir to the VSB checkout)

OUT = L.C0 / 't5'
OUT.mkdir(exist_ok=True)
RES = OUT / 't5_results.jsonl'


def main():
    workers = int(sys.argv[1])
    repos = sys.argv[2:]
    entries = [e for e in L.VGT.load_entries(L.VGT.DATASET) if e['lean_root'] in repos]
    done = set()
    if RES.exists():
        for line in RES.read_text().splitlines():
            if line.strip():
                done.add(json.loads(line)['id'])
    todo = [e for e in entries if e['id'] not in done]
    print(f'{len(entries)} tasks for {repos}; {len(done & {e["id"] for e in entries})} done; {len(todo)} to run',
          flush=True)
    repl = L.LocalDockerREPL()
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex, open(RES, 'a') as f:
        futs = {ex.submit(L.VGT.verify_one, repl, e): e for e in todo}
        for i, fu in enumerate(as_completed(futs), 1):
            e = futs[fu]
            try:
                r = fu.result()
            except Exception as exc:   # recorded as a failure, never dropped
                r = {'id': e['id'], 'thm_name': e['thm_name'], 'lean_root': e['lean_root'], 'success': False,
                     'error': f'runner exception: {exc}'}
            r['workers'] = workers
            f.write(json.dumps(r) + '\n')
            f.flush()
            print(f"[{i}/{len(todo)}] {'PASS' if r['success'] else 'FAIL'} {r['lean_root']}/{r['thm_name']} "
                  f"({r.get('time_s', '?')}s)", flush=True)
    print(f'wall {time.time() - t0:.0f}s', flush=True)
    rows = [json.loads(x) for x in RES.read_text().splitlines() if x.strip()]
    ids = {e['id'] for e in entries}
    if ids <= {r['id'] for r in rows}:
        (L.C0 / 'done' / ('t5.' + '+'.join(repos))).touch()


if __name__ == '__main__':
    main()

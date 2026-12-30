#!/usr/bin/env python3
"""D1run recovery (pod restart 2026-12-30 ~22:45Z): integrity of the saved files before any rerun. Read-only; stdlib only.
Writes ~/d1s0/recover/integrity.json and ~/d1s0/recover/saved.sha256 (sha256 of every file checked)."""
import gzip, hashlib, json, os, subprocess, sys, time
from pathlib import Path
H = Path.home(); OUT = H / 'd1s0' / 'recover'; OUT.mkdir(exist_ok=True)
res, sums = {'started': time.strftime('%FT%TZ', time.gmtime())}, []

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

def check_file(p):
    """parse check by type; returns (ok, n_records, error)"""
    p = Path(p)
    try:
        if p.name.endswith('.jsonl.gz'):
            n = 0
            with gzip.open(p, 'rt', encoding='utf-8') as f:
                for l in f:
                    json.loads(l); n += 1
            return True, n, None
        if p.suffix == '.jsonl':
            n = 0
            data = p.read_bytes()
            if data and not data.endswith(b'\n'):
                return False, None, 'last line not newline-terminated'
            for l in data.decode('utf-8').splitlines():
                if l.strip():
                    json.loads(l); n += 1
            return True, n, None
        if p.suffix == '.json':
            json.loads(p.read_text(encoding='utf-8')); return True, 1, None
        return True, None, None
    except Exception as e:  # noqa
        return False, None, repr(e)[:300]

def walk(tag, root, skip=()):
    root = Path(root); bad, files, tmp = [], 0, []
    counts = {}
    for p in sorted(root.rglob('*')):
        if not p.is_file() or any(s in p.parts for s in skip):
            continue
        if p.name.endswith('.tmp'):
            tmp.append(str(p))
        ok, n, err = check_file(p)
        files += 1
        sums.append(f'{sha(p)}  {p}')
        if not ok:
            bad.append(dict(file=str(p), error=err))
        if n is not None:
            counts[str(p.relative_to(root))] = n
    res[tag] = dict(root=str(root), files=files, bad=bad, tmp_leftovers=tmp, records=counts)

# 1. code at 7cadce8 (manifest made on pop-os from the deployed git-archive tgz)
r = subprocess.run(['sha256sum', '-c', '--quiet', str(OUT / 'code_7cadce8.sha256')], cwd=H / 'd1s0', capture_output=True, text=True)
res['code_7cadce8'] = dict(rc=r.returncode, failures=(r.stdout + r.stderr)[-2000:])
# 2. the run's own checksum files (as in checks_s0.sh)
for name, cwd, cmd in (('config', H / 'd1s0/nsdt_fv/d1', 'sha256sum -c --quiet CONFIG.sha256'),
                       ('adapters', H / 'd1s0', 'grep adapter_model nsdt_fv/runs/N3/pod_outputs.sha256 | sha256sum -c --quiet'),
                       ('runs_D1_evidence', H / 'd1s0/nsdt_fv/runs/D1', 'sha256sum -c --quiet SHA256SUMS'),
                       ('snap_copy_vs_0846', H / 'd1', 'sha256sum -c --quiet snapprep/copy_after.sha256'),
                       ('snap_src_vs_0846', H / 'd1', 'sha256sum -c --quiet snapprep/src_after.sha256')):
    r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True)
    res['sums_' + name] = dict(cmd=cmd, rc=r.returncode, failures=(r.stdout + r.stderr)[-2000:])
json.dump(res, open(OUT / 'integrity.json', 'w'), indent=1)
# 3. saved outputs: pilot (complete 12:33Z), step 0 gen (14:45Z), CPU outputs of 15:35-15:50Z, forensics
walk('pilot', H / 'd1/pilot')
walk('step0', H / 'd1s0/step0')
walk('forensics', H / 'd1s0/forensics')
for f in ('n2/prep/items.json', 'n2/prep/gt_jobs.jsonl'):
    ok, n, err = check_file(H / f); sums.append(f'{sha(H / f)}  {H / f}')
    res['input_' + f] = dict(ok=ok, records=n, error=err)
res['finished'] = time.strftime('%FT%TZ', time.gmtime())
json.dump(res, open(OUT / 'integrity.json', 'w'), indent=1)
(OUT / 'saved.sha256').write_text('\n'.join(sums) + '\n')
print('INTEGRITY DONE', flush=True)

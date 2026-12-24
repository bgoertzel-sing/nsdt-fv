#!/usr/bin/env python3
"""N2 lean-mlir prep: copy of nsdt_fv/c1/c1_extract.py with two changes (marked LM): (1) after a failed
'lake build <all modules>', the one-module-at-a-time retry covers only the modules that are still unbuilt (C1 retried
every module; a built module's retry is a no-op that still costs a Lake start, about 9,000 of them for lean-mlir@w2);
(2) LM_MODES (comma-separated) may restrict the ntp-toolkit modes run (default: all five, as C1); a mode left out is
reported as 'not_run' in extract_summary.json. The fallback extractor always runs.
Original docstring:
C1 extraction driver (pod side), plan 8.2 C1 and Appendix A.

For one snapshot (<repo>@w<j>, built by c1_build.sh, toolkit binaries from c1_toolkit.sh):
  1. the project modules = every .olean under the snapshot's own .lake/build whose .lean source is in the repository;
  2. ntp-toolkit, per mode with a binary (full_proof_training_data, training_data, premises, declarations, imports):
     'lake env <binary> <Module>' per module, stdout -> out/<snap>/<Dir>/<Module>.jsonl (the directory names of the
     toolkit's run_pipeline.py), with a per-module timeout and a done marker per (mode, module);
  3. the Appendix A fallback extractor (nsdt_fv/data/fallback_extract.lean, 'lake env lean --run') over all project
     modules at once -> out/<snap>/Fallback/env.jsonl. It runs on every snapshot: it is the extractor of record for
     the modes the toolkit could not build, and the source of the data card's environment facts.
Times per mode and per snapshot go to out/<snap>/extract_summary.json; the done marker done/extract.<snap> is written
only when every (mode, module) pair has a row. A memory guard delays new jobs while the cgroup is above 70%.
Usage: c1_extract.py <snap> [--workers 6] [--timeout 1800]
"""
import argparse
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

C1 = Path(os.environ.get('C1', os.path.expanduser('~/c1')))
MODES = {'full_proof_training_data': 'FullProof', 'training_data': 'TacticPrediction', 'premises': 'Premises',
         'declarations': 'Declarations', 'imports': 'Imports'}
ENV = dict(os.environ)
ENV['PATH'] = os.path.expanduser('~/.elan/bin') + ':' + ENV.get('PATH', '')
for k in ('http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY'):
    ENV.pop(k, None)


def cg(name):
    try:
        return int(Path('/sys/fs/cgroup/' + name).read_text().split()[0])
    except (OSError, ValueError):
        return None


def anon_bytes():
    """Anonymous (non-reclaimable) memory of the cgroup; memory.current also counts the page cache, which the
    builds and the extraction fill and the kernel reclaims under pressure."""
    try:
        for ln in Path('/sys/fs/cgroup/memory.stat').read_text().splitlines():
            if ln.startswith('anon '):
                return int(ln.split()[1])
    except OSError:
        pass
    return cg('memory.current') or 0


def wait_mem(limit_frac=0.7):
    lim = cg('memory.max') or 64 * 2 ** 30
    while anon_bytes() > limit_frac * lim:
        time.sleep(5)


def project_modules(d: Path):
    """Built modules whose source is in the repository (not in .lake, not the injected toolkit)."""
    srcs = {}
    for p in d.rglob('*.lean'):
        rel = p.relative_to(d)
        if rel.parts[0] in ('.lake', 'ntp', 'lake-packages') or rel.name.startswith('lakefile'):
            continue
        srcs[str(rel)] = p
    mods = set()
    for lib in [d / '.lake' / 'build' / 'lib', d / '.lake' / 'build' / 'lib' / 'lean']:
        if not lib.is_dir():
            continue
        for o in lib.rglob('*.olean'):
            rel = o.relative_to(lib)
            if rel.parts[0] == 'lean' and lib.name == 'lib':
                continue
            mod_rel = str(rel)[:-6] + '.lean'
            for s in srcs:
                if s == mod_rel or s.endswith('/' + mod_rel):
                    mods.add(str(rel)[:-6].replace('/', '.'))
                    break
    return sorted(m for m in mods if not m.startswith(('TrainingData', 'scripts')))


def source_modules(d: Path):
    """Module names of the repository's .lean files (srcDir from the lakefile stripped)."""
    lf = d / 'lakefile.lean' if (d / 'lakefile.lean').exists() else d / 'lakefile.toml'
    txt = lf.read_text(errors='replace') if lf.exists() else ''
    import re
    srcdirs = set(re.findall(r'srcDir\s*:?=\s*"([^"]+)"', txt)) - {'ntp'}
    out = []
    for p in sorted(d.rglob('*.lean')):
        rel = p.relative_to(d)
        if rel.parts[0] in ('.lake', 'ntp', 'lake-packages') or rel.name.startswith('lakefile'):
            continue
        r = str(rel)[:-5]
        for sd in srcdirs:
            sd = sd.strip('./')
            if sd and r.startswith(sd + '/'):
                r = r[len(sd) + 1:]
        out.append(r.replace('/', '.'))
    return out


def build_all(d: Path, out: Path):
    """'lake build' builds only the default targets' import closure; the other source files of the repository are
    built here as module targets (failures are tolerated and counted; a file outside every lean_lib cannot be built)."""
    marker = out / 'build_all.json'
    if marker.exists():
        return json.loads(marker.read_text())
    cands = source_modules(d)
    t0 = time.time()
    with open(out / 'build_all.log', 'w') as f:
        r = subprocess.run(['lake', 'build'] + cands, cwd=d, stdout=f, stderr=subprocess.STDOUT, env=ENV, timeout=7200)
    res = {'candidates': len(cands), 'rc': r.returncode, 'seconds': round(time.time() - t0, 1)}
    if r.returncode != 0:      # one module at a time, so that one bad file does not hide the others
        t1 = time.time()
        fails = []
        built_now = set(project_modules(d))   # LM: retry only what is still unbuilt
        for m in [c for c in cands if c not in built_now]:
            with open(out / 'build_all.log', 'a') as f:
                rr = subprocess.run(['lake', 'build', m], cwd=d, stdout=f, stderr=subprocess.STDOUT, env=ENV,
                                    timeout=3600)
            if rr.returncode != 0:
                fails.append(m)
        res.update(per_module_seconds=round(time.time() - t1, 1), failed_modules=fails)
    marker.write_text(json.dumps(res, indent=1))
    return res


T0 = time.time()
T_START = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('snap')
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--timeout', type=int, default=1800)
    a = ap.parse_args()
    d = C1 / 'snap' / a.snap
    out = C1 / 'out' / a.snap
    out.mkdir(parents=True, exist_ok=True)
    ba = build_all(d, out)
    mods = project_modules(d)
    srcmods = sorted(str(p.relative_to(d))[:-5] for p in d.rglob('*.lean')
                     if p.relative_to(d).parts[0] not in ('.lake', 'ntp') and not p.name.startswith('lakefile'))
    (out / 'modules.json').write_text(json.dumps({'built': mods, 'n_source_files': len(srcmods)}, indent=1))
    log_path = out / 'extract_log.jsonl'
    lock = threading.Lock()

    def log(row):
        with lock:
            with open(log_path, 'a') as f:
                f.write(json.dumps(row) + '\n')

    mt_path = out / 'mode_times.json'
    mode_times = json.loads(mt_path.read_text()) if mt_path.exists() else {}
    summary = {'snapshot': a.snap, 'n_modules_built': len(mods), 'n_source_files': len(srcmods), 'build_all': ba,
               'modes': {}}
    complete = True
    lm_modes = [x for x in os.environ.get('LM_MODES', '').split(',') if x]   # LM
    for mode, dname in MODES.items():
        exe = d / '.ntpbin' / mode
        if lm_modes and mode not in lm_modes:   # LM
            summary['modes'][mode] = {'extractor': 'not_run', 'reason': 'LM_MODES'}
            continue
        if not exe.exists():
            summary['modes'][mode] = {'extractor': 'fallback'}
            continue
        commit = (d / '.ntpbin' / (mode + '.commit')).read_text().strip()
        od = out / dname
        od.mkdir(exist_ok=True)

        def job(m, mode=mode, od=od, exe=exe):
            if (od / (m + '.done')).exists():
                return 'skip'
            wait_mem()
            t0 = time.time()
            try:
                with open(od / (m + '.jsonl'), 'w') as fo, open(od / (m + '.err'), 'w') as fe:
                    r = subprocess.run(['lake', 'env', str(exe), m], cwd=d, stdout=fo, stderr=fe, env=ENV,
                                       timeout=a.timeout)
                rc = r.returncode
            except subprocess.TimeoutExpired:
                rc = 'timeout'
            n = sum(1 for _ in open(od / (m + '.jsonl'), errors='replace'))
            log({'mode': mode, 'module': m, 'rc': rc, 'lines': n, 'seconds': round(time.time() - t0, 2),
                 'end': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
            (od / (m + '.done')).write_text(json.dumps({'rc': rc, 'lines': n}))
            return rc
        t0 = time.time()
        with ThreadPoolExecutor(a.workers) as ex:
            rcs = list(ex.map(job, mods))
        if sum(1 for r in rcs if r != 'skip'):
            # time of the invocations that ran modules of this mode (a resumed run adds its part)
            mode_times[mode] = round(mode_times.get(mode, 0) + time.time() - t0, 1)
        summary['modes'][mode] = {'extractor': 'toolkit', 'toolkit_commit': commit, 'wall_s': mode_times.get(mode),
                                  'modules': len(mods), 'rc_nonzero': sum(1 for r in rcs if r not in (0, 'skip')),
                                  'skipped_done': sum(1 for r in rcs if r == 'skip')}
    # fallback extractor, one process per module (some repositories have modules that cannot be imported together)
    fb = out / 'Fallback'
    fb.mkdir(exist_ok=True)
    script = C1 / 'bin' / 'fallback_extract.lean'

    def fjob(m):
        if (fb / (m + '.done')).exists():
            prev = json.loads((fb / (m + '.done')).read_text())
            if prev.get('ok'):
                return prev
        wait_mem()
        t0 = time.time()
        with open(fb / (m + '.err'), 'w') as fe:
            try:
                r = subprocess.run(['lake', 'env', 'lean', '--run', str(script), str(fb / (m + '.jsonl')), m] +
                                   [x for x in mods if x != m], cwd=d, stdout=fe, stderr=subprocess.STDOUT, env=ENV,
                                   timeout=a.timeout)
                rc = r.returncode
            except subprocess.TimeoutExpired:
                rc = 'timeout'
        p = fb / (m + '.jsonl')
        ok = rc == 0 and p.exists() and '"rec":"end"' in p.read_text(errors='replace')[-300:]
        res = {'rc': rc, 'ok': ok, 'seconds': round(time.time() - t0, 2)}
        log({'mode': 'fallback', 'module': m, **res})
        (fb / (m + '.done')).write_text(json.dumps(res))
        return res
    skipped_fb = {m for m in mods if (fb / (m + '.done')).exists() and
                  json.loads((fb / (m + '.done')).read_text()).get('ok')}
    t0 = time.time()
    with ThreadPoolExecutor(a.workers) as ex:
        fres = list(ex.map(fjob, mods))
    ran = sum(1 for m in mods if not m in skipped_fb)
    if ran:
        # the fallback is rerun as a whole when its script changes; its time is that of the latest full run, plus
        # resumed parts
        mode_times['fallback'] = round((mode_times.get('fallback', 0) if ran < len(mods) else 0) + time.time() - t0, 1)
    mt_path.write_text(json.dumps(mode_times, indent=1))
    summary['mode_times'] = mode_times
    summary['fallback'] = {'extractor': 'fallback_extract.lean', 'wall_s': mode_times.get('fallback'),
                           'modules': len(mods), 'ok': sum(1 for r in fres if r['ok']),
                           'failed': [m for m, r in zip(mods, fres) if not r['ok']]}
    # structural check: every module must yield a complete fallback file (an 'end' record); a module that fails is
    # listed and the snapshot is not marked done
    complete = complete and len(fres) == len(mods) and all(r['ok'] for r in fres)
    for mode, dname in MODES.items():
        if summary['modes'][mode]['extractor'] == 'toolkit':
            done = sum(1 for m in mods if (out / dname / (m + '.done')).exists())
            summary['modes'][mode]['modules_done'] = done
            complete = complete and done == len(mods)
    summary['complete'] = complete
    # wall time of every invocation (a resumed snapshot has more than one; the extraction time is their sum)
    inv_path = out / 'invocations.json'
    invs = json.loads(inv_path.read_text()) if inv_path.exists() else []
    invs.append({'start': T_START, 'end': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                 'seconds': round(time.time() - T0, 1), 'note': 'c1_extract.py run'})
    inv_path.write_text(json.dumps(invs, indent=1))
    summary['invocations'] = invs
    summary['extraction_wall_s_total'] = round(sum(i['seconds'] for i in invs), 1)
    (out / 'extract_summary.json').write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary), flush=True)
    if complete:
        (C1 / 'done' / ('extract.' + a.snap)).touch()


if __name__ == '__main__':
    main()

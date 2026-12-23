#!/usr/bin/env python3
"""N2 checker (order t-2026-12-23-nsdt-fv-n2-g1-retry): C3's c2_check.py (C1's fast checker with C2's 'cand'/'gt'
jobs and C3's repl_crash handling) with two N2 changes, everything else unchanged:
  1. standalone jobs (finer obligations, job field 'standalone': true): the job's statement is N1's standalone theorem
     (its own name), checked as N1 checked it: in the environment just before the parent declaration, without the
     parent's attributes/modifiers and without the parent's mutual block; helper lemmas of the model before it.
  2. axiom audit (N_PLAN 2a amendment 5): after a 'pass' without a sorry warning, '#print axioms <name>' runs in the
     resulting environment; the row records 'axioms' (list) or 'axioms_error'. The job field 'thm_name' names the
     theorem (full name first, then the name as written in the statement); if neither resolves, the axioms of every
     constant the check added (result environment minus the environment before it) are collected.

C2 checker docstring (unchanged):
C2 checker: C1's fast checker (c1/c1_check.py, copied unchanged except for the 'cand' and 'gt' job kinds and the
file header) used for C2's model candidates. A 'cand' job is the stream obligation's own statement (from C1's
extraction, never the model's) followed by the model's proof, with the model's helper lemmas (if any) placed just
before the statement, checked in the environment just before the declaration, exactly as T7 does it. 'pass' = no error
message and no 'declaration uses sorry' warning; the timeout is the notebook's CHECK_TIMEOUT (300 s). A 'gt' job is
T7 with C2's timeout (the known-answer canary for the 523 test obligations).

Original C1 docstring:
C1 checker for stream obligations (pod side): the baseline tactic list (data card) and T7 (round trip).

It extends C0's fast checker (c0_fast.py: leanprover-community/repl under 'lake env' in the built snapshot, cached
environments, the same verdict reading) from benchmark tasks to stream obligations, whose file prefix is the source of
their file up to the declaration (the extractor's srcUpToDecl / declaration range). The obligations of one file are
checked in one REPL process in file order: the file is elaborated chunk by chunk (prefix up to the first obligation,
then from each obligation to the next) and each obligation's candidates are checked in the environment just before
it. If a chunk fails to elaborate where the whole prefix would not (a chunk boundary inside a 'mutual' block or a
'... in' command), the file falls back to elaborating each obligation's whole prefix ('full' mode); rows whose
prefix itself has errors are flagged prefix_error.

Job kinds:
  baseline  the plan's baseline tactic list (section 7: rfl, simp, simp_all, omega, decide, grind, aesop, or the
            subset present in the snapshot's toolchain), each tactic as the whole proof of the statement, in order,
            until one closes it, under a 30 s budget for the list. 'closed' = no error and no sorry warning.
            A tactic missing from the toolchain or the file's imports fails with a parse/unknown-tactic error and
            is recorded as unavailable.
  t7        the statement and the ground-truth proof re-inserted after the file prefix (timeout 120 s).
            'pass' = no error message; a 'declaration uses sorry' warning is reported separately.
Input: a JSONL of jobs {job, kind, snapshot, file, prefix_len, statement, proof?}; output: <out>/rows.jsonl,
resumable per job; summary.json; done marker only for a complete run.
Usage: c1_check.py --jobs J --out DIR --workers 8 [--snapshots a,b]
"""
import argparse
import json
import os
import queue
import re
import signal
import subprocess
import threading
import sys
import time
from pathlib import Path

C1 = Path(os.environ.get('C1', os.path.expanduser('~/c1')))
C0 = Path(os.environ.get('C0', os.path.expanduser('~/c0')))
ENV = dict(os.environ)
ENV['PATH'] = os.path.expanduser('~/.elan/bin') + ':' + ENV.get('PATH', '')
for k in ('http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY'):
    ENV.pop(k, None)
TACTICS = ['rfl', 'simp', 'simp_all', 'omega', 'decide', 'grind', 'aesop']
BUDGET = 30.0
T7_TIMEOUT = 120
CAND_TIMEOUT = int(os.environ.get('C2_CHECK_TIMEOUT', '300'))
MEM_GUARD = float(os.environ.get('C1_MEM_GUARD', '0.6'))
CHUNK_TIMEOUT, PREFIX_TIMEOUT = 300, 900
sys.path.insert(0, str(C0 / 'bin'))
from c0_split import BARE_END, MUTUAL, _peel_point   # noqa: E402  (C0 rev 2 split rules, unit-tested there)


def placement(text, plen):
    """Where the environment for a declaration starting at plen must be taken, as C0's split does it: trailing
    attributes, doc/line comments, modifiers and '... in' command modifiers belong to the declaration's command
    (peeled into the tail); a declaration inside an unclosed 'mutual' block cannot be elaborated alone, so its
    environment is taken before the 'mutual' line and the whole block (to its 'end') is the unit.
    -> (env_at, in_mutual, block_end)"""
    cut = plen
    while True:
        p = _peel_point(text[:cut])
        if p is None:
            break
        cut = p
    opens = list(MUTUAL.finditer(text[:cut]))
    if opens and not BARE_END.search(text, opens[-1].end(), cut):
        m = opens[-1].start()
        while True:
            p = _peel_point(text[:m])
            if p is None:
                break
            m = p
        e = BARE_END.search(text, plen)
        return m, True, (e.end() if e else len(text))
    return cut, False, None


def repl_binary(snap):
    repo, w = snap.split('@')
    if w == 'w2':
        return C0 / 'repl' / repo / '.lake' / 'build' / 'bin' / 'repl'
    tc = (C1 / 'snap' / snap / 'lean-toolchain').read_text().strip().split(':')[-1]
    p = C1 / 'repl' / tc / '.lake' / 'build' / 'bin' / 'repl'
    if p.exists():
        return p
    return C0 / 'repl' / repo / '.lake' / 'build' / 'bin' / 'repl'      # same toolchain as c* (lfrp v4.9.0-rc2)


class ReplTimeout(Exception):
    pass


class ReplExited(RuntimeError):
    pass


class Repl:
    def __init__(self, snap):
        self.snap = snap
        self.p = subprocess.Popen(['stdbuf', '-oL', 'lake', 'env', str(repl_binary(snap))], cwd=C1 / 'snap' / snap,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                  encoding='utf-8', env=ENV, start_new_session=True)
        self.q = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        for line in self.p.stdout:
            self.q.put(line)
        self.q.put(None)

    def send(self, obj, timeout):
        self.p.stdin.write(json.dumps(obj, ensure_ascii=False) + '\n\n')
        self.p.stdin.flush()
        buf, deadline = [], time.time() + timeout
        while True:
            rem = deadline - time.time()
            if rem <= 0:
                raise ReplTimeout()
            try:
                line = self.q.get(timeout=rem)
            except queue.Empty:
                raise ReplTimeout()
            if line is None:
                raise ReplExited('repl exited')
            if line.strip() == '' and buf:
                try:
                    return json.loads(''.join(buf))
                except json.JSONDecodeError:
                    continue
            elif line.startswith('uncaught exception') and not buf:
                return {'message': line.strip()}
            elif line.strip():
                buf.append(line)

    def kill(self):
        try:
            os.killpg(self.p.pid, signal.SIGKILL)
        except OSError:
            pass
        self.p.wait()


def errors(resp):
    if 'env' not in resp:
        return [str(resp.get('message', resp))[:300]]
    return [(str(m.get('pos')) + ' ' + m.get('data', ''))[:300] for m in resp.get('messages', [])
            if m.get('severity') == 'error']


def uses_sorry(resp):
    return any('declaration uses' in m.get('data', '') and 'sorry' in m.get('data', '')
               for m in resp.get('messages', []))


AX_RE = re.compile(r"depends on axioms: \[(.*?)\]", re.S)


NAMES_CMD = ('open Lean Elab Command in\n#eval show CommandElabM Unit from do\n  let env ← getEnv\n'
             '  logInfo (String.intercalate "\\n" (env.constants.map₂.toList.map (fun p => toString p.1)))')


def env_names(repl, env):
    r = repl.send({'cmd': NAMES_CMD, 'env': env}, 120)
    if any(x.get('severity') == 'error' for x in r.get('messages', [])):
        return None
    return {n for x in r.get('messages', []) for n in x.get('data', '').split('\n') if n}


def audit_axioms(repl, resp, j, prefix_env=None):
    """N2: '#print axioms' on the checked theorem in the environment the check produced.
    -> {'axioms': [...]} or {'axioms_error': text}. Names tried: the job's thm_name, then the name in the statement."""
    env = resp.get('env')
    if env is None:
        return {'axioms_error': 'no env'}
    names = []
    if j.get('thm_name'):
        names.append(j['thm_name'])
    m = re.search(r'\b(?:theorem|lemma)\s+([^\s:({\[]+)', j['statement'])
    if m:
        nm = m.group(1).split('.{')[0]
        if nm not in names:
            names.append(nm)
    last = None
    for nm in names:
        try:
            r = repl.send({'cmd': f'#print axioms {nm}', 'env': env}, 60)
        except Exception as e:          # a timeout or exit here is not a verdict on the proof
            return {'axioms_error': type(e).__name__}
        msgs = r.get('messages', [])
        if any(x.get('severity') == 'error' for x in msgs):
            last = ' | '.join(x.get('data', '')[:150] for x in msgs)
            continue
        data = ' '.join(x.get('data', '') for x in msgs)
        mm = AX_RE.search(data)
        if mm:
            return {'axioms': sorted(a.strip() for a in mm.group(1).split(',') if a.strip()), 'axioms_name': nm}
        if 'does not depend on any axioms' in data:
            return {'axioms': [], 'axioms_name': nm}
        last = data[:200]
    # the name does not resolve (e.g. an instance whose generated name differs): the constants the check added are the
    # names of the result environment that the environment before it lacks; the union of their axioms is used
    try:
        before, after = env_names(repl, prefix_env), env_names(repl, env)
    except Exception as e:
        return {'axioms_error': (last or 'no name')[:200] + ' | diff ' + type(e).__name__}
    if before is None or after is None:
        return {'axioms_error': (last or 'no name')[:200] + ' | diff failed'}
    new = sorted(after - before)
    if not new or len(new) > 200:
        return {'axioms_error': (last or 'no name')[:200] + f' | diff {len(new)} names'}
    axs = set()
    for nm in new:
        try:
            r = repl.send({'cmd': f'#print axioms {nm}', 'env': env}, 60)
        except Exception as e:
            return {'axioms_error': 'diff print ' + type(e).__name__}
        msgs = r.get('messages', [])
        data = ' '.join(x.get('data', '') for x in msgs)
        mm = AX_RE.search(data)
        if mm:
            axs |= {a.strip() for a in mm.group(1).split(',') if a.strip()}
        elif 'does not depend on any axioms' not in data:
            return {'axioms_error': f'diff print failed for {nm}: ' + data[:150]}
    return {'axioms': sorted(axs), 'axioms_name': 'env-diff:' + ','.join(new)[:300]}


def cg(name):
    try:
        return int(Path('/sys/fs/cgroup/' + name).read_text().split()[0])
    except (OSError, ValueError):
        return None


def rss_of_repls():
    tot = 0
    for p in Path('/proc').glob('[0-9]*'):
        try:
            cmd = (p / 'cmdline').read_bytes()
            if b'/bin/repl' in cmd:
                for ln in (p / 'status').read_text().splitlines():
                    if ln.startswith('VmRSS:'):
                        tot += int(ln.split()[1]) * 1024
        except OSError:
            pass
    return tot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jobs', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--snapshots', default='')
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = [json.loads(x) for x in open(a.jobs) if x.strip()]
    if a.snapshots:
        keep = set(a.snapshots.split(','))
        jobs = [j for j in jobs if j['snapshot'] in keep]
    rows_path = out / 'rows.jsonl'
    done = set()
    if rows_path.exists():
        for ln in rows_path.read_text().splitlines():
            if ln.strip():
                done.add(json.loads(ln)['job'])
    resumed = bool(done)
    groups = {}
    for j in jobs:
        if j['job'] in done:
            continue
        groups.setdefault((j['snapshot'], j['file']), []).append(j)
    gq = queue.Queue()
    for k in sorted(groups, key=lambda k: -len(groups[k])):
        gq.put((k, sorted(groups[k], key=lambda j: (j['prefix_len'], j['job']))))
    lock = threading.Lock()
    fout = open(rows_path, 'a')
    stats = {'repl_starts': 0, 'timeouts': 0, 'repl_crashes': 0, 'full_mode_files': 0, 'mem_restarts': 0, 'chunk_s': 0.0}
    mem_limit = cg('memory.max') or 64 * 2 ** 30
    werr = []

    def write(row):
        with lock:
            fout.write(json.dumps(row) + '\n')
            fout.flush()

    def new_repl(snap):
        with lock:
            stats['repl_starts'] += 1
        return Repl(snap)

    def check_tail(repl, snap, env, tail, timeout):
        cmd = {'cmd': tail}
        if env is not None:
            cmd['env'] = env
        return repl.send(cmd, timeout)

    def run_group(key, js):
        snap, rel = key
        text = (C1 / 'snap' / snap / rel).read_text(errors='replace')
        for j in js:
            j['env_at'], j['in_mutual'], j['block_end'] = placement(text, j['prefix_len'])
        js = sorted(js, key=lambda j: (j['env_at'], j['prefix_len'], j['job']))
        while rss_of_repls() > MEM_GUARD * mem_limit:
            with lock:
                stats['mem_restarts'] += 1
            time.sleep(10)
        repl = new_repl(snap)
        mode, env, pos, env_err = 'chunk', None, 0, None
        dead = None          # set when elaborating this file's prefix timed out: the rest of the file is not tried
        try:
            for j in js:
                row = {'job': j['job'], 'kind': j['kind'], 'snapshot': snap}
                if dead is not None:
                    row.update(result='prefix_timeout', note='an earlier prefix of this file timed out at ' + dead)
                    write(row)
                    continue
                plen = j['env_at']
                t0 = time.time()
                if j['kind'] == 'baseline' and j['in_mutual']:
                    row.update(result='in_mutual', note='inside a mutual block: the statement cannot be checked alone')
                    write(row)
                    continue
                # environment just before the declaration
                try:
                    if mode == 'chunk' and plen > pos:
                        chunk = text[pos:plen]
                        if chunk.strip():
                            cmd = {'cmd': chunk}
                            if env is not None:
                                cmd['env'] = env
                            r = repl.send(cmd, CHUNK_TIMEOUT)
                            errs = errors(r)
                            if errs and 'env' in r:
                                # does the whole prefix fail too? then the file itself has errors: keep chunking
                                r2 = repl.send({'cmd': text[:plen]}, PREFIX_TIMEOUT)
                                if errors(r2):
                                    env, env_err = r.get('env', env), errs[0]
                                else:
                                    mode, env, env_err = 'full', r2.get('env'), None
                                    with lock:
                                        stats['full_mode_files'] += 1
                            elif errs:
                                env_err = errs[0]
                            else:
                                env = r.get('env', env)
                        pos = plen
                    elif mode == 'full':
                        r = repl.send({'cmd': text[:plen]}, PREFIX_TIMEOUT)
                        errs = errors(r)
                        env, env_err = r.get('env'), (errs[0] if errs else None)
                    with lock:
                        stats['chunk_s'] += time.time() - t0
                except ReplTimeout:
                    row.update(result='prefix_timeout')
                    write(row)
                    with lock:
                        stats['timeouts'] += 1
                    dead = f'prefix_len {plen}'
                    continue
                except ReplExited:
                    # C3: the REPL process died while elaborating the prefix; the rest of the file is not tried
                    row.update(result='prefix_crash')
                    write(row)
                    with lock:
                        stats['repl_crashes'] += 1
                    dead = f'prefix_len {plen} (repl exited)'
                    continue
                row['mode'] = mode
                if env_err:
                    row['prefix_error'] = env_err[:200]
                lead = text[j['env_at']:j['prefix_len']]      # peeled attributes/comments/modifiers
                stmt = lead + j['statement'].rstrip()
                if j.get('standalone'):
                    stmt = j['statement'].rstrip()             # N2: N1's standalone theorem, no parent modifiers
                if j['in_mutual']:
                    row['in_mutual'] = True
                if j['kind'] in ('t7', 'gt', 'cand'):
                    pf = j['proof'].strip()
                    tail = stmt + (' ' if pf.startswith(':=') else '\n') + pf
                    if j['in_mutual'] and not j.get('standalone'):
                        # the unit is the whole mutual block of the source, with this declaration's statement and
                        # proof re-inserted in place
                        tail = text[j['env_at']:j['prefix_len']] + j['statement'].rstrip() + \
                            (' ' if pf.startswith(':=') else '\n') + pf + text[j['decl_end']:j['block_end']] \
                            if j.get('decl_end') else text[j['env_at']:j['block_end']]
                    if j['kind'] == 'cand' and (j.get('aux') or '').strip():
                        tail = j['aux'].strip() + '\n\n' + tail          # helper lemmas just before the statement
                    tmo = T7_TIMEOUT if j['kind'] == 't7' else CAND_TIMEOUT
                    tc = time.time()
                    try:
                        r = check_tail(repl, snap, env, tail, tmo)
                        errs = errors(r)
                        row.update(result='fail' if errs else 'pass', sorry=uses_sorry(r),
                                   error=errs[0] if errs else None, check_s=round(time.time() - tc, 3))
                        if not errs and not row['sorry']:
                            row.update(audit_axioms(repl, r, j, env))
                    except ReplTimeout:
                        row.update(result='timeout', check_s=tmo)
                        with lock:
                            stats['timeouts'] += 1
                        repl.kill()
                        repl = new_repl(snap)
                        mode, env, pos = 'full', None, 0
                    except ReplExited:
                        # C3: the REPL process died on this proof (deterministically, retried for 46 h on the pod);
                        # recorded as a non-pass like a timeout, the REPL restarted and the next job re-elaborated
                        row.update(result='repl_crash', check_s=round(time.time() - tc, 3))
                        with lock:
                            stats['repl_crashes'] += 1
                        repl.kill()
                        repl = new_repl(snap)
                        mode, env, pos = 'full', None, 0
                else:
                    tried, closed_by, unavailable, left = [], None, [], BUDGET
                    for tac in TACTICS:
                        if left <= 0:
                            break
                        tc = time.time()
                        try:
                            r = check_tail(repl, snap, env, stmt + ' := by\n  ' + tac, left)
                        except ReplTimeout:
                            tried.append(tac + ':timeout')
                            with lock:
                                stats['timeouts'] += 1
                            repl.kill()
                            repl = new_repl(snap)
                            mode, env, pos = 'full', None, 0
                            left = 0
                            break
                        left -= time.time() - tc
                        errs = errors(r)
                        if errs and ('unknown tactic' in errs[0] or ('unknown' in errs[0] and tac in errs[0])):
                            unavailable.append(tac)
                        if not errs and not uses_sorry(r):
                            closed_by = tac
                            break
                        tried.append(tac)
                    row.update(result='closed' if closed_by else ('budget' if left <= 0 else 'open'),
                               closed_by=closed_by, tried=tried, unavailable=unavailable,
                               check_s=round(BUDGET - max(left, 0), 3))
                row['elapsed_s'] = round(time.time() - t0, 3)
                write(row)
        finally:
            repl.kill()

    def worker(wid):
        try:
            while True:
                try:
                    key, js = gq.get_nowait()
                except queue.Empty:
                    return
                run_group(key, js)
        except Exception as exc:
            with lock:
                werr.append(f'worker {wid}: {type(exc).__name__}: {str(exc)[:200]}')

    t0 = time.time()
    ths = [threading.Thread(target=worker, args=(i,)) for i in range(a.workers)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    wall = time.time() - t0
    fout.close()
    rows = [json.loads(x) for x in rows_path.read_text().splitlines() if x.strip()]
    res = {}
    for r in rows:
        res.setdefault(r['kind'], {}).setdefault(r['result'], 0)
        res[r['kind']][r['result']] += 1
    complete = not werr and {j['job'] for j in jobs} <= {r['job'] for r in rows}
    summ = {'jobs': len(jobs), 'rows': len(rows), 'results': res, 'wall_s': round(wall, 1), 'workers': a.workers,
            'resumed': resumed, 'worker_errors': werr, 'complete': complete, **stats,
            'prefix_error_rows': sum(1 for r in rows if r.get('prefix_error')),
            'full_mode_rows': sum(1 for r in rows if r.get('mode') == 'full'), 'tactics': TACTICS,
            'budget_s': BUDGET, 't7_timeout_s': T7_TIMEOUT, 'cand_timeout_s': CAND_TIMEOUT}
    (out / 'summary.json').write_text(json.dumps(summ, indent=1))
    print(json.dumps(summ), flush=True)
    if complete:
        (out / 'complete').touch()


if __name__ == '__main__':
    main()

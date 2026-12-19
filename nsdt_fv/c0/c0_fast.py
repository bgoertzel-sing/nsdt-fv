#!/usr/bin/env python3
"""C0 fast checker with cached prefix environments (pod side), for T6 and the throughput measurement.

Each candidate is turned into the exact Lean file VeriSoftBench's checker would compile (verify_ground_truth.verify_one
-> LeanREPL.verify_proof -> utils.format_generated_lean, run with compilation stubbed out so only the text is
captured). The file is split at the theorem statement: the prefix (imports + local context) is elaborated once per
REPL process by leanprover-community/repl ('lake env repl' in the built repository) and its environment is cached;
each candidate's tail (statement + proof + rest) is then checked in that environment, followed by '#print axioms'.
The split (c0_split.py) moves attributes, comments, '... in' command modifiers and an unclosed 'mutual' block into the
tail. The check compiles the same text as the benchmark's file, but as two REPL commands; rows whose prefix itself
fails are marked prefix_error=True, because such a verdict does not depend on the candidate.
Verdict categories (nsdt_fv/backends/base.py): ok, error, timeout, sorry, axiom. 'sorry' = VSB's syntactic
sorry/admit check or sorryAx among the theorem's axioms; 'axiom' = any axiom other than propext, Classical.choice,
Quot.sound; 'error' = an error message in the prefix or the tail; 'timeout' = no answer within --timeout seconds
(the REPL process is killed and restarted, its cache is lost and rebuilt on demand).
An 'ok' whose '#print axioms' could not resolve the theorem name keeps category 'ok' and is flagged
axioms_unresolved=True (counted in the summary), so it can be separated from an axiom-checked 'ok'.

Output: $C0/fast/<run_id>/checks.jsonl (one line per check) and summary.json (wall time, checks/hour, prefix
builds, peak memory). Resumable per (task, candidate); a resumed run is flagged and is not used as a measurement.
Usage: c0_fast.py --run-id R --workers P --repos a,b [--tasks-per-repo N] [--sample N --seed S] [--timeout 60]
                  [--tasks id,id] [--kinds gt,sorry,...]
"""
import argparse
import hashlib
import json
import os
import queue
import random
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vsb_local as L   # noqa: E402
from c0_split import split_file   # noqa: E402

ALLOWED_AXIOMS = {'propext', 'Classical.choice', 'Quot.sound'}
KINDS = ['gt', 'sorry', 'simp', 'rfl', 'omega', 'trivial']
RESTART_AFTER_TASKS = 8
# Memory guard, added after the first full run at P=12 lost the pod's container (restart at 21:40:55Z, every process
# gone, with 12 REPLs on clean at once): a worker whose turn comes while the REPLs together hold more than
# MEM_GUARD of the cgroup limit restarts its own REPL first, which frees that REPL's cached environments.
MEM_GUARD = float(os.environ.get('C0_MEM_GUARD', '0.6'))


def candidate_text(entry, kind):
    if kind == 'gt':
        return entry.get('ground_truth_proof', '')
    return ':= by\n  ' + kind


# ---------------------------------------------------------------- capture of the benchmark's file text
class Capture(L.LocalDockerREPL):
    def verify_proof(self, thm_name, repo_name, rel_path, local_context, theorem_stmt, theorem_proof, proof_id,
                     aux_lemmas, suffix, debug_output_path=None):
        self.cap = {'stmt': theorem_stmt.replace('\\n', '\n')}
        return super().verify_proof(thm_name, repo_name, rel_path, local_context, theorem_stmt, theorem_proof,
                                    proof_id, aux_lemmas, suffix, debug_output_path)

    def _docker_write_file(self, container_path, content, timeout=30):
        self.cap['content'] = content

    def _docker_rm_file(self, container_path, timeout=10):
        pass

    def compile_file(self, lean_root, rel_path, validate_benchmark=False):
        return True, ''


def prepare(cap_repl, entry, kind):
    """-> dict(prefix, tail, syntactic_sorry, split_ok) or dict(error=...)"""
    e = dict(entry)
    e['ground_truth_proof'] = candidate_text(entry, kind)
    cap_repl.cap = {}
    r = L.VGT.verify_one(cap_repl, e)
    if 'content' not in cap_repl.cap:
        return {'error': r.get('error') or 'no file produced'}
    content, stmt = cap_repl.cap['content'], cap_repl.cap['stmt']
    # rev 2 (review 1, finding 2): attributes, comments, '... in' modifiers and an unclosed 'mutual' block before the
    # statement go into the tail (c0_split.py). Rev 1 moved only a single '@[...]' line, so the prefix of 11 tasks
    # ended mid-command and every candidate of those tasks was 'error'.
    prefix, tail, split_ok, how = split_file(content, stmt)
    return {'prefix': prefix, 'tail': tail, 'syntactic_sorry': not r['success'], 'split_ok': split_ok,
            'split_how': how}


# ---------------------------------------------------------------- REPL process
class ReplTimeout(Exception):
    pass


class Repl:
    def __init__(self, repo):
        self.repo = repo
        exe = L.C0 / 'repl' / repo / '.lake' / 'build' / 'bin' / 'repl'
        # stdbuf -oL: the REPL at v4.9.0-rc1 (lean-formal-reasoning-program) does not flush stdout after an answer,
        # so on a pipe the answer only appears at exit; line buffering makes every REPL answer arrive at once.
        self.p = subprocess.Popen(['stdbuf', '-oL', 'lake', 'env', str(exe)], cwd=L.LEAN_REPOS / repo, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', env=L.ENV,
                                  start_new_session=True)
        self.q = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()
        self.envs = {}       # sha(prefix) -> (env id, prefix had errors)
        self.tasks = 0

    def _reader(self):
        for line in self.p.stdout:
            self.q.put(line)
        self.q.put(None)

    def send(self, obj, timeout):
        # raw UTF-8, not \\u escapes: the older REPL (v4.9) rejects escaped non-ASCII text ("Could not parse JSON")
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
                raise RuntimeError('repl exited')
            if line.strip() == '' and buf:
                try:
                    return json.loads(''.join(buf))
                except json.JSONDecodeError:
                    continue
            elif line.startswith('uncaught exception') and not buf:
                return {'message': line.strip()}      # REPL-level failure printed as plain text
            elif line.strip():
                buf.append(line)

    def kill(self):
        try:
            os.killpg(self.p.pid, signal.SIGKILL)
        except OSError:
            pass
        self.p.wait()


def has_error(resp):
    if 'env' not in resp:          # REPL-level failure (e.g. unparsable command)
        return True
    return any(m.get('severity') == 'error' for m in resp.get('messages', []))


def first_error(resp):
    if 'env' not in resp:
        return str(resp.get('message', resp))[:300]
    for m in resp.get('messages', []):
        if m.get('severity') == 'error':
            return (str(m.get('pos')) + ' ' + m.get('data', ''))[:300]
    return None


def axioms_of(resp):
    for m in resp.get('messages', []):
        d = m.get('data', '')
        if 'does not depend on any axioms' in d:
            return []
        mm = re.search(r'depends on axioms: \[(.*)\]', d, re.S)
        if mm:
            return [a.strip() for a in mm.group(1).split(',') if a.strip()]
    return None


# ---------------------------------------------------------------- memory sampling
def cg(name):
    try:
        return int(Path('/sys/fs/cgroup/' + name).read_text().split()[0])
    except (OSError, ValueError):
        return None


def rss_of_tree():
    tot = 0
    for p in Path('/proc').glob('[0-9]*'):
        try:
            cmd = (p / 'cmdline').read_bytes()
            if b'/c0/repl/' in cmd and b'/bin/repl' in cmd:
                for ln in (p / 'status').read_text().splitlines():
                    if ln.startswith('VmRSS:'):
                        tot += int(ln.split()[1]) * 1024
        except OSError:
            pass
    return tot


class MemMon(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.peak_cg, self.peak_rss, self.stop = 0, 0, False

    def run(self):
        while not self.stop:
            self.peak_cg = max(self.peak_cg, cg('memory.current') or 0)
            self.peak_rss = max(self.peak_rss, rss_of_tree())
            time.sleep(2)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-id', required=True)
    ap.add_argument('--workers', type=int, required=True)
    ap.add_argument('--repos', required=True)
    ap.add_argument('--tasks-per-repo', type=int, default=0)
    ap.add_argument('--sample', type=int, default=0)
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--timeout', type=int, default=60)
    ap.add_argument('--tasks', default='', help='comma-separated task ids (pilot runs)')
    ap.add_argument('--kinds', default=','.join(KINDS), help='candidate kinds to check')
    a = ap.parse_args()
    kinds = a.kinds.split(',')
    repos = a.repos.split(',')
    out = L.C0 / 'fast' / a.run_id
    out.mkdir(parents=True, exist_ok=True)
    entries = [e for e in L.VGT.load_entries(L.VGT.DATASET) if e['lean_root'] in repos]
    entries.sort(key=lambda e: (repos.index(e['lean_root']), e['id']))
    if a.tasks_per_repo:
        keep, seen = [], {}
        for e in entries:
            seen[e['lean_root']] = seen.get(e['lean_root'], 0) + 1
            if seen[e['lean_root']] <= a.tasks_per_repo:
                keep.append(e)
        entries = keep
    if a.tasks:
        ids = {int(x) for x in a.tasks.split(',')}
        entries = [e for e in entries if e['id'] in ids]
    cands = [(e, k) for e in entries for k in kinds]
    if a.sample:
        cands = random.Random(a.seed).sample(cands, a.sample)
        cands.sort(key=lambda c: (repos.index(c[0]['lean_root']), c[0]['id'], KINDS.index(c[1])))
    res_path = out / 'checks.jsonl'
    done = set()
    if res_path.exists():
        for ln in res_path.read_text().splitlines():
            if ln.strip():
                r = json.loads(ln)
                done.add((r['task'], r['kind']))
    resumed = bool(done)
    # prepare texts (single thread; file assembly only)
    cap = Capture()
    t_prep = time.time()
    jobs = {}
    for e, k in cands:
        if (e['id'], k) in done:
            continue
        jobs.setdefault(e['id'], {'entry': e, 'items': []})['items'].append((k, prepare(cap, e, k)))
    t_prep = time.time() - t_prep
    tq = queue.Queue()
    for j in jobs.values():
        tq.put(j)
    lock = threading.Lock()
    fout = open(res_path, 'a')
    stats = {'prefix_builds': 0, 'prefix_s': 0.0, 'timeouts': 0, 'restarts': 0, 'split_fail': 0, 'mem_restarts': 0}
    mem_limit = cg('memory.max') or 64 * 2 ** 30
    mon = MemMon()
    mon.start()

    def write(row):
        with lock:
            fout.write(json.dumps(row) + '\n')
            fout.flush()

    worker_errors = []

    def worker(wid):
        try:
            _worker(wid)
        except Exception as exc:     # recorded; the run is then not marked done
            with lock:
                worker_errors.append(f'worker {wid}: {type(exc).__name__}')

    def _worker(wid):
        repl = None
        while True:
            try:
                job = tq.get_nowait()
            except queue.Empty:
                break
            e = job['entry']
            repo = e['lean_root']
            if repl is not None and repl.tasks > 1 and rss_of_tree() > MEM_GUARD * mem_limit:
                repl.kill()
                repl = None
                with lock:
                    stats['mem_restarts'] += 1
            if repl is not None and (repl.repo != repo or repl.tasks >= RESTART_AFTER_TASKS):
                repl.kill()
                repl = None
            if repl is None:
                repl = Repl(repo)
                with lock:
                    stats['restarts'] += 1
            repl.tasks += 1
            for kind, prep in job['items']:
                row = {'run': a.run_id, 'task': e['id'], 'repo': repo, 'kind': kind, 'worker': wid}
                t0 = time.time()
                if 'error' in prep:
                    row.update(category='error', note='prep: ' + prep['error'][:200], elapsed_s=0.0,
                               prefix_cached=None)
                    write(row)
                    continue
                if not prep['split_ok']:
                    with lock:
                        stats['split_fail'] += 1
                try:
                    key = hashlib.sha256(prep['prefix'].encode()).hexdigest()
                    cached = key in repl.envs
                    if not cached:
                        tp = time.time()
                        if prep['prefix'].strip():
                            pr = repl.send({'cmd': prep['prefix']}, a.timeout * 5)
                            repl.envs[key] = (pr.get('env'), first_error(pr) if has_error(pr) else None)
                        else:
                            repl.envs[key] = (None, None)
                        with lock:
                            stats['prefix_builds'] += 1
                            stats['prefix_s'] += time.time() - tp
                    penv, perr = repl.envs[key]
                    tc = time.time()
                    cmd = {'cmd': prep['tail']}
                    if penv is not None:
                        cmd['env'] = penv
                    resp = repl.send(cmd, a.timeout)
                    if prep.get('split_how'):
                        row['split_how'] = '+'.join(prep['split_how'])
                    if perr or has_error(resp):
                        cat = 'error'
                        row['msg'] = ('prefix: ' + perr) if perr else first_error(resp)
                        if perr:
                            row['prefix_error'] = True
                    elif prep['syntactic_sorry']:
                        cat = 'sorry'
                    else:
                        ax = axioms_of(repl.send({'cmd': '#print axioms ' + e['thm_name'], 'env': resp['env']},
                                                 a.timeout))
                        row['axioms'] = ax
                        if ax is None:
                            cat = 'ok'           # name not resolvable from the tail's scope; flagged below
                            row['axioms_unresolved'] = True
                        elif 'sorryAx' in ax:
                            cat = 'sorry'
                        elif set(ax) - ALLOWED_AXIOMS:
                            cat = 'axiom'
                        else:
                            cat = 'ok'
                    row.update(category=cat, prefix_cached=cached, check_s=round(time.time() - tc, 3))
                except ReplTimeout:
                    row.update(category='timeout', prefix_cached=None)
                    with lock:
                        stats['timeouts'] += 1
                    repl.kill()
                    repl = Repl(repo)
                    with lock:
                        stats['restarts'] += 1
                except RuntimeError as exc:
                    row.update(category='error', note=f'repl: {exc}', prefix_cached=None)
                    repl.kill()
                    repl = Repl(repo)
                row['elapsed_s'] = round(time.time() - t0, 3)
                write(row)
        if repl is not None:
            repl.kill()

    t0 = time.time()
    ths = [threading.Thread(target=worker, args=(i,)) for i in range(a.workers)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    wall = time.time() - t0
    mon.stop = True
    fout.close()
    rows = [json.loads(x) for x in res_path.read_text().splitlines() if x.strip()]
    n_new = sum(len(j['items']) for j in jobs.values())
    cats = {}
    for r in rows:
        cats[r['category']] = cats.get(r['category'], 0) + 1
    summ = {'run_id': a.run_id, 'workers': a.workers, 'repos': repos, 'n_checks_total': len(rows),
            'n_checks_this_invocation': n_new, 'resumed': resumed, 'wall_s': round(wall, 1),
            'prep_s': round(t_prep, 1),
            'checks_per_hour': round(n_new / wall * 3600, 1) if wall > 0 else None,
            'categories': cats, 'cpu_max': Path('/sys/fs/cgroup/cpu.max').read_text().strip(),
            'mem_max_bytes': cg('memory.max'), 'peak_cgroup_mem_bytes': mon.peak_cg,
            'peak_cgroup_mem_kernel_bytes': cg('memory.peak'), 'peak_repl_rss_bytes': mon.peak_rss,
            'timeout_s': a.timeout, 'kinds': kinds, 'restart_after_tasks': RESTART_AFTER_TASKS,
            'mem_guard': MEM_GUARD, **stats,
            'prefix_error_rows': sum(1 for r in rows if r.get('prefix_error')),
            'axioms_unresolved_rows': sum(1 for r in rows if r.get('axioms_unresolved')),
            'split_peel_rows': sum(1 for r in rows if 'peel' in r.get('split_how', '')),
            'split_mutual_rows': sum(1 for r in rows if 'mutual' in r.get('split_how', '')),
            'worker_errors': worker_errors}
    complete = not worker_errors and {(c[0]['id'], c[1]) for c in cands} <= {(r['task'], r['kind']) for r in rows}
    summ['complete'] = complete
    (out / 'summary.json').write_text(json.dumps(summ, indent=1))
    print(json.dumps(summ), flush=True)
    if complete:                     # rev 2: the done marker only for a run whose every candidate has a row
        (L.C0 / 'done' / ('fast.' + a.run_id)).touch()


if __name__ == '__main__':
    main()

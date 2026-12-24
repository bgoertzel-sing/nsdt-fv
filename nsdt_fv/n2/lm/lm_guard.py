#!/usr/bin/env python3
"""N2 lean-mlir prep (new, not a copy): memory, pause and CPU-budget guard for the lean-mlir queue (pod side).

Every 5 s: the process tree of the queue driver (pid in $C1/run/driver.pid, all descendants by parent pid, which also
covers REPLs started in their own session). If /sys/fs/cgroup/memory.current > STOP_GIB (44) or the file
$C1/pause exists, SIGSTOP every process of the tree (driver included); when stopped, SIGCONT them once memory.current
< CONT_GIB (36) and no pause file. Every action logged in $C1/logs/guard.log.
Every 30 s: CPU seconds of the tree (utime+stime+cutime+cstime of each live process: a reaped descendant's time is in
its reaper's cutime) -> $C1/run/cpu_live.json, keyed by driver pid (one queue session each); totals over sessions per
phase. The driver writes its phase to $C1/run/phase ('build' or 'post'). When the build-phase total exceeds
BUDGET_S (8 CPU-hours) the guard writes $C1/run/BUDGET_STOP and terminates the tree (SIGCONT, then SIGTERM to
each exact pid). Stop the guard: touch $C1/guard.stop.
"""
import json
import os
import signal
import time
from pathlib import Path

LM = Path(os.environ.get('C1', os.path.expanduser('~/n2/lm')))
STOP_B = float(os.environ.get('STOP_GIB', '44')) * 2 ** 30
CONT_B = float(os.environ.get('CONT_GIB', '36')) * 2 ** 30
BUDGET_S = float(os.environ.get('BUDGET_S', str(8 * 3600)))
TCK = os.sysconf('SC_CLK_TCK')
LOG = LM / 'logs' / 'guard.log'


def log(msg):
    with open(LOG, 'a') as f:
        f.write(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()) + ' ' + msg + '\n')


def mem():
    return int(Path('/sys/fs/cgroup/memory.current').read_text())


def stat(pid):
    try:
        s = Path(f'/proc/{pid}/stat').read_text()
    except OSError:
        return None
    rest = s[s.rfind(')') + 2:].split()
    # rest[0]=state, rest[1]=ppid, utime=rest[11], stime=rest[12], cutime=rest[13], cstime=rest[14]
    return {'state': rest[0], 'ppid': int(rest[1]), 'cpu': sum(int(x) for x in rest[11:15]) / TCK}


def tree(root):
    st = {}
    for p in os.listdir('/proc'):
        if p.isdigit():
            x = stat(int(p))
            if x:
                st[int(p)] = x
    if root not in st:
        return {}
    kids = {}
    for p, x in st.items():
        kids.setdefault(x['ppid'], []).append(p)
    out, todo = {}, [root]
    while todo:
        p = todo.pop()
        out[p] = st[p]
        todo += kids.get(p, [])
    return out


def sig(pids, s):
    n = 0
    for p in pids:
        try:
            os.kill(p, s)
            n += 1
        except OSError:
            pass
    return n


def main():
    log(f'guard start pid {os.getpid()} stop_gib {STOP_B / 2**30} cont_gib {CONT_B / 2**30} budget_s {BUDGET_S}')
    stopped, last_cpu, peak = False, 0, 0
    live_p = LM / 'run' / 'cpu_live.json'
    while not (LM / 'guard.stop').exists():
        try:
            root = int((LM / 'run' / 'driver.pid').read_text().split()[0])
        except (OSError, ValueError):
            root = None
        t = tree(root) if root else {}
        m = mem()
        peak = max(peak, m)
        pause = (LM / 'pause').exists()
        if t and not stopped and (m > STOP_B or pause):
            n = sig(sorted(t), signal.SIGSTOP)
            stopped = True
            log(f'SIGSTOP {n} pids (memory.current {m / 2**30:.1f} GiB, pause file {pause})')
        elif stopped and m < CONT_B and not pause:
            n = sig(sorted(t), signal.SIGCONT)
            stopped = False
            log(f'SIGCONT {n} pids (memory.current {m / 2**30:.1f} GiB)')
        elif stopped and not t:
            stopped = False
        if time.time() - last_cpu >= 30 and t:
            last_cpu = time.time()
            live = json.loads(live_p.read_text()) if live_p.exists() else {}
            phase = (LM / 'run' / 'phase').read_text().strip() if (LM / 'run' / 'phase').exists() else 'build'
            cpu = round(sum(x['cpu'] for x in t.values()), 1)
            key = str(root)
            # a session's cpu splits over phases: what accrues while the driver is in a phase counts for it
            ent = live.get(key) or {'phase': None, 'done': {}, 'phases': {}, 'start': 0.0}
            if ent['phase'] != phase:
                if ent['phase'] is not None:
                    ent['done'] = dict(ent['phases'])
                    ent['start'] = cpu
                ent['phase'] = phase
            ent['phases'] = dict(ent['done'])
            ent['phases'][phase] = round(ent['done'].get(phase, 0) + cpu - ent['start'], 1)
            ent.update(cpu_s=cpu, updated=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                       peak_mem_gib=round(peak / 2**30, 2))
            live[key] = ent
            live_p.write_text(json.dumps(live, indent=1))
            build_total = sum(e['phases'].get('build', 0) for e in live.values())
            if build_total > BUDGET_S and phase == 'build' and not (LM / 'run' / 'BUDGET_STOP').exists():
                (LM / 'run' / 'BUDGET_STOP').write_text(json.dumps({'build_cpu_s': build_total, 'at': time.time()}))
                sig(sorted(t), signal.SIGCONT)
                n = sig(sorted(p for p in t if p != root), signal.SIGTERM)
                sig([root], signal.SIGTERM)
                log(f'BUDGET exceeded: build-phase cpu {build_total:.0f} s > {BUDGET_S:.0f} s; SIGTERM {n + 1} pids')
        time.sleep(5)
    log('guard stopped')


if __name__ == '__main__':
    main()

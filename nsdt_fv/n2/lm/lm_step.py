#!/usr/bin/env python3
"""N2 lean-mlir prep (new, not a copy): run one step of the queue under 'nice -n 19 taskset -c $LM_CPUS' and record
its wall time, exit code and CPU seconds (user+sys of all waited-for descendants, RUSAGE_CHILDREN) as one row of
$C1/cpu_steps.csv. Refuses to start when the CPU budget stop file $C1/run/BUDGET_STOP exists (written by lm_guard.py).
Usage: lm_step.py <label> <phase> -- <command...>      (phase: build = counts against the 8 CPU-hour budget, post = after)
"""
import os
import resource
import subprocess
import sys
import time
from pathlib import Path

LM = Path(os.environ.get('C1', os.path.expanduser('~/n2/lm')))
CPUS = os.environ.get('LM_CPUS', '20-23')


def main():
    label, phase = sys.argv[1], sys.argv[2]
    cmd = sys.argv[sys.argv.index('--') + 1:]
    if (LM / 'run' / 'BUDGET_STOP').exists():
        print(f'{label}: budget stop file present, not started', flush=True)
        sys.exit(3)
    csv = LM / 'cpu_steps.csv'
    if not csv.exists():
        csv.write_text('label,phase,start_utc,end_utc,wall_s,cpu_user_s,cpu_sys_s,maxrss_kb,exit\n')
    start = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    t0 = time.time()
    r = subprocess.run(['nice', '-n', '19', 'taskset', '-c', CPUS] + cmd)
    ru = resource.getrusage(resource.RUSAGE_CHILDREN)
    with open(csv, 'a') as f:
        f.write(f"{label},{phase},{start},{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())},"
                f"{round(time.time() - t0, 1)},{round(ru.ru_utime, 1)},{round(ru.ru_stime, 1)},{ru.ru_maxrss},"
                f"{r.returncode}\n")
    sys.exit(r.returncode)


if __name__ == '__main__':
    main()

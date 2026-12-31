#!/usr/bin/env python3
"""D1run review 1, finding 4 (A7): rebuild the timing numbers from the generator outputs, unit configs, prompt files,
GPU ledgers and generator logs, instead of printing the saved forensics/pace.json.

  pace     : the same quantities as forensics.py part_pace (samples, seconds per sample per unit, prompt and answer token
             lengths, cut-offs, planned samples), computed here from the committed files; recompute.sh compares the result
             with forensics/pace.json.
  overhead : per step 0 unit, ledger seconds minus the seconds of its logged generation calls ("call k/n: N prompts in Xs",
             whole seconds as logged). Completed units and the interrupted unit are kept apart: the interrupted unit
             (no finished call) is time spent on that unit up to the limit stop, not model-loading overhead. For it the
             last engine-initialisation time in its log and the gen stop time (logs/step0.gen_exit) are given.
Offline, CPU only. Writes <out>/pace.json and <out>/overhead.json.
  python3 nsdt_fv/runs/D1run/scripts/pace_recompute.py nsdt_fv/runs/D1run <out dir>      (from the repository root)
"""
import gzip
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(REPO / 'nsdt_fv' / 'n2'))
from nsdt_fv.d1 import common as Q  # noqa: E402

CALL = re.compile(r'call \d+/\d+: \d+ prompts in (\d+)s')
INIT = re.compile(r'(\d\d-\d\d \d\d:\d\d:\d\d) \[core\.py:\d+\] init engine')


def pace(root):
    led = json.loads((root / 'gpu_ledger.json').read_text())
    units = {}
    for unit, sec in led['units'].items():
        g = Q.read_samples(root / 'gens' / unit) if (root / 'gens' / unit).exists() else {}
        pt = [int(r.get('prompt_tokens') or 0) for r in g.values()]
        nt = [int(r.get('n_tokens') or 0) for r in g.values()]
        c = json.loads((root / 'cfg' / f'{unit}.json').read_text())
        prompts = root / 'prompts' / Path(c['prompts']).name          # the pod path, mapped into this directory
        planned = sum(1 for _ in gzip.open(prompts, 'rt')) * c['n']
        units[unit] = dict(seconds=round(sec, 1), samples=len(g), planned_samples=planned,
                           s_per_sample=round(sec / len(g), 3) if g else None,
                           prompt_tokens_mean=round(sum(pt) / len(pt)) if pt else None,
                           prompt_tokens_max=max(pt) if pt else None,
                           answer_tokens_mean=round(sum(nt) / len(nt)) if nt else None,
                           answer_tokens_max=max(nt) if nt else None,
                           cut_off=sum(str(r.get('finish')) == 'length' for r in g.values()))
    tot = sum(u['samples'] for u in units.values())
    return dict(seconds=round(led['seconds'], 1), samples=tot,
                s_per_sample=round(led['seconds'] / tot, 3) if tot else None, units=units)


def overhead(run):
    root = run / 'step0'
    led = json.loads((root / 'gpu_ledger.json').read_text())['units']
    units, done, cut = {}, [], []
    for unit, sec in led.items():
        log = (root / 'logs' / f'{unit}.log').read_text(errors='replace')
        calls = [float(x) for x in CALL.findall(log)]
        finished = 'done in' in log
        u = dict(ledger_s=round(sec, 1), _sec=sec, calls=len(calls), call_s=sum(calls), outside_calls_s=round(sec - sum(calls), 1),
                 finished=finished)
        if not finished:
            init = INIT.findall(log)
            u['last_engine_init'] = ('2026-' + init[-1].replace(' ', 'T') + 'Z') if init else None
        units[unit] = u
        (done if finished else cut).append(u)
    stop = (run / 'logs' / 'step0.gen_exit').read_text().split()
    res = dict(units=units,
                completed_units=len(done),
                completed_outside_calls_s=round(sum(u['_sec'] - u['call_s'] for u in done), 1),
                completed_outside_calls_s_per_unit=round(sum(u['_sec'] - u['call_s'] for u in done) / len(done), 1),
                completed_call_s=sum(u['call_s'] for u in done),
                interrupted_units=[k for k, u in units.items() if not u['finished']],
                interrupted_s=round(sum(u['_sec'] for u in cut), 1), gen_stop=' '.join(stop))
    for u in units.values():
        del u['_sec']
    return res


def main():
    run, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    res = {name: pace(run / name) for name in ('step0', 'pilot')}
    res['planned_s_per_sample'] = Q.load_config().get('gpu_seconds_per_sample')
    Q.write_json(out / 'pace.json', res)
    ov = overhead(run)
    Q.write_json(out / 'overhead.json', ov)
    print('step0', res['step0']['samples'], 'samples', res['step0']['seconds'], 's =', res['step0']['s_per_sample'],
          's/sample; planned', res['planned_s_per_sample'])
    print('outside logged generation calls:', ov['completed_outside_calls_s'], 's over', ov['completed_units'],
          'completed units (', ov['completed_outside_calls_s_per_unit'], 's each ); interrupted',
          ov['interrupted_units'], ov['interrupted_s'], 's; last engine init',
          [ov['units'][k].get('last_engine_init') for k in ov['interrupted_units']], ';', ov['gen_stop'])


if __name__ == '__main__':
    main()

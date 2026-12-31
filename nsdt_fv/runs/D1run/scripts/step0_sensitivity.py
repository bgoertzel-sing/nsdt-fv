#!/usr/bin/env python3
"""D1run review 1 (findings 1-3): step 0 pooled solve rates and two sensitivity checks, from the committed gens and check
rows, with run_step0's own functions (same cell rule, same 'solved', same module-clustered bootstrap) as
scripts/step0_per_stage.py. Offline, CPU only. Writes <root>/report_sensitivity.json. None of this is a verdict.

  rates        : P, H, H_curated solved percent pooled over stages 2-5 and without iris-lean@w1 (finding 3).
  no_leak      : the same and the three differences with the stage 4 items removed whose prompt (any arm) holds human proof
                 text (prompt_proof_audit.json, finding 1 / U2). Post hoc: an exclusion chosen after the outputs were seen.
  watchdog_ub  : an upper bound for the watchdog (finding 2 / U1): every row the resumed check wrote under the 12 GiB
                 watchdog (rows after the first --resumed-from rows) whose result is repl_crash or prefix_crash is counted
                 as a pass. The watchdog cannot have changed more than these rows.
  python3 nsdt_fv/runs/D1run/scripts/step0_sensitivity.py --root <step0 dir> --audit <prompt_proof_audit.json> \
      --resumed-from 3988                                                     (from the repository root)
"""
import argparse, json, sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(REPO / 'nsdt_fv' / 'n2'))
from nsdt_fv.d1 import run_step0 as S  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument('--root', required=True); ap.add_argument('--audit', required=True)
ap.add_argument('--resumed-from', type=int, required=True); a = ap.parse_args()
cfg = S.Q.load_config(); c, root = cfg['step0'], Path(a.root)
ids, stages = S.items_of(c['stages'])
module = {m['id']: m['module'] for m in S.V.load_manifest()}
rowlist = [json.loads(l) for l in open(root / 'check' / 'rows.jsonl')]
rows = {r['job']: r for r in rowlist}
watched = {r['job'] for r in rowlist[a.resumed_from:] if r['result'] in ('repl_crash', 'prefix_crash')}
leak = {(j, i) for j, i in json.load(open(a.audit))['affected_step0_items']['any']}
seeds, arms, excl = c['training_seeds'], c['arms'], c['exclude_check']


def cells(as_pass=frozenset()):
    cell, touched = {}, set()
    for u in S.units(root):
        _, sj, s, arm = u.split('.')
        for (i, _), r in S.Q.read_samples(root / 'gens' / u).items():
            k = (int(sj[5:]), i, int(s[1:]), arm)
            job = f"{i}|{S.L2.cand_hash(r['cand'])}" if r['cand'] else None
            row = rows.get(job) if job else None
            ok = bool(row and S.solved(row))
            if job in as_pass:
                touched.add(k); ok = True
            cell[k] = cell.get(k, False) or ok
    return cell, touched


def summary(cell, keep):
    mean = lambda j, i, arm: sum(cell[(j, i, s, arm)] for s in seeds) / len(seeds)  # noqa: E731
    res = dict(items=len(keep), solved_percent={x: 100 * sum(mean(j, i, x) for j, i in keep) / len(keep) for x in arms})
    for name, x, y in (('H-P', 'H', 'P'), ('H_curated-P', 'H_curated', 'P'), ('H_curated-H', 'H_curated', 'H')):
        d = [mean(j, i, x) - mean(j, i, y) for j, i in keep]
        res[name] = dict(by_module=S.interval(d, [j for j, _ in keep], [module[i] for _, i in keep], c['bootstrap_draws'],
                                              c['bootstrap_seed']),
                         by_theorem=S.interval(d, [j for j, _ in keep], [i for _, i in keep], c['bootstrap_draws'],
                                               c['bootstrap_seed']))
    return res


def table(cell):
    have = sorted({(j, i) for j, i, _, _ in cell if all((j, i, s, x) in cell for s in seeds for x in arms)})
    noiris = [(j, i) for j, i in have if stages[j - 1] not in excl]
    return have, {'stages 2-5': summary(cell, have), 'without ' + ','.join(excl): summary(cell, noiris)}


base, _ = cells()
have, rates = table(base)
out = dict(rates=rates)
nl = [(j, i) for j, i in have if (j, i) not in leak]
out['no_leak'] = dict(items_removed=sorted([j, i] for j, i in have if (j, i) in leak),
                      **{'stages 2-5': summary(base, nl),
                         'without ' + ','.join(excl): summary(base, [(j, i) for j, i in nl if stages[j - 1] not in excl])})
ub, touched = cells(frozenset(watched))
_, ubt = table(ub)
flipped = sorted({(j, i, s, arm) for j, i, s, arm in touched if ub[(j, i, s, arm)] and not base[(j, i, s, arm)]})
out['watchdog_ub'] = dict(rows_counted_as_pass=len(watched), cells_touched=len(touched),
                          cells_flipped_to_solved=[list(k) for k in flipped], **ubt)
S.Q.write_json(root / 'report_sensitivity.json', out)
print(json.dumps(out, indent=1))

#!/usr/bin/env python3
"""C2 bookkeeping on the pod: check jobs from generations, status line, best base, and the report (pod port of the
notebook's "checks", "metrics, gate G1, report" cells; the Google Doc writer is dropped, results go to ~/c2/commit).

  c2_units.py jobs <unit>      ~/c2/gens/<unit>/chunk_*.jsonl.gz -> ~/c2/check/<unit>/jobs.jsonl (one job per distinct
                               candidate of an obligation; rewritten as chunks arrive; c2_check.py resumes by job id)
  c2_units.py status           one line per unit (prompts generated, checks done, pass@8 so far)
  c2_units.py best             the base with the highest max(B0, B1) pass@8 (stage average), then the others
  c2_units.py report [--final] ~/c2/commit/c2_report.{json,md}
"""
import gzip
import hashlib
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import c2_lib as L2  # noqa: E402

HOME = Path(os.path.expanduser('~'))
C1 = Path(os.environ.get('C1', HOME / 'c1'))
C2 = Path(os.environ.get('C2', HOME / 'c2'))
BASES = ['AI-MO/Kimina-Prover-RL-1.7B', 'AI-MO/Kimina-Prover-RL-0.6B', 'Qwen/Qwen3-1.7B']
# C3 order (C2b): C2_BASES (space-separated) restricts the bases, e.g. the G1 rerun on Qwen3-1.7B only
if os.environ.get('C2_BASES'):
    BASES = os.environ['C2_BASES'].split()
SHORT = {b: b.split('/')[-1].lower() for b in BASES}
FROZEN = [('B0', 'curated'), ('B1', 'retrieved')]
B6_MODES = ['curated', 'retrieved']
N_SAMPLES = 8
G1_MARGIN = 0.10


def unit_name(b, arm, mode=None):
    return f"{SHORT.get(b, b)}__{arm}" + (f"__{mode}" if mode else '')


def all_units():
    out = []
    for b in BASES:
        out += [unit_name(b, a, m) for a, m in FROZEN] + [unit_name(b, 'B6', m) for m in B6_MODES]
    return out


def load_obs():
    obs = {}
    for l in open(C1 / 'stream' / 'obligations.jsonl'):
        o = json.loads(l)
        obs[o['id']] = o
    return obs


def baseline_closed(path=None):
    """Ids of the obligations C1's baseline tactic list closed, from C1's baseline checker rows (job 'b:<id>', last
    row per job, result 'closed'). The stream's own 'closed_by_baseline_tactics' field is not used: data/stream.py
    writes it as False for Lean obligations and no C1 step writes the baseline verdict back (review 1 of C2).
    Returns (closed ids, Counter of results over all rows). A missing file is an error, not an empty set."""
    p = Path(path) if path else Path(os.environ.get('C1_BASELINE_ROWS', C1 / 'check' / 'baseline' / 'rows.jsonl'))
    if not p.exists():
        raise SystemExit(f'C1 baseline rows not found: {p} (set C1_BASELINE_ROWS)')
    last = {}
    for l in p.read_text().splitlines():
        if l.strip():
            r = json.loads(l)
            if r.get('job', '').startswith('b:'):
                last[r['job'][2:]] = r.get('result')
    return {i for i, v in last.items() if v == 'closed'}, last


def budget_stats(records):
    """Where the token limits bit, over a unit's generation records.

    Budget mode (records carry 'forced', c2_gen.py with think_budget/answer_budget): 'reasoning_forced' is the share
    of samples whose reasoning was still open at think_budget and was closed by the forcing sentence; 'answer_cut'
    is the share whose answer phase ended at answer_budget (finish 'length'). Without a budget (one phase of
    max_tokens): 'reasoning_forced' None, 'generation_cut' the share ending at max_tokens.
    Also the extraction outcome per (forced, cut) cell and checkable candidates per cell."""
    n, forced, cut, budget_mode = 0, 0, 0, False
    cells = defaultdict(Counter)
    for r in records:
        n += 1
        f = r.get('forced')
        if f is not None:
            budget_mode = True
        c = r.get('finish') == 'length'
        forced += bool(f)
        cut += c
        key = f"{'forced' if f else 'closed'}/{'cut' if c else 'complete'}" if f is not None else ('cut' if c else 'complete')
        cells[key][r['extract']] += 1
    sh = lambda x: round(x / n, 4) if n else None
    out = {'mode': 'budget' if budget_mode else 'single', 'samples': n,
           'reasoning_forced': sh(forced) if budget_mode else None,
           'answer_cut': sh(cut) if budget_mode else None,
           'generation_cut': None if budget_mode else sh(cut),
           'by_cell': {k: dict(v) for k, v in sorted(cells.items())},
           'candidates_by_cell': {k: v.get('ok', 0) + v.get('proof only', 0) for k, v in sorted(cells.items())}}
    return out


def gen_records(unit):
    for f in sorted((C2 / 'gens' / unit).glob('chunk_*.jsonl.gz')):
        for line in gzip.open(f, 'rt'):
            yield json.loads(line)


def job_id(unit, oid, h):
    return f'{unit}|{oid}|{h}'


def cmd_jobs(unit):
    obs = load_obs()
    out = C2 / 'check' / unit
    out.mkdir(parents=True, exist_ok=True)
    seen, lines = set(), []
    for r in gen_records(unit):
        if not r['cand']:
            continue
        h = L2.cand_hash(r['cand'])
        j = job_id(unit, r['id'], h)
        if j in seen:
            continue
        seen.add(j)
        o = obs[r['id']]
        lines.append(json.dumps({'job': j, 'kind': 'cand', 'snapshot': o['snapshot_id'], 'file': o['file'],
                                 'prefix_len': int(o['prefix_len']), 'statement': o['thm_stmt'],
                                 'decl_end': int(o['decl_end']) if o.get('decl_end') else None,
                                 'proof': r['cand']['proof'], 'aux': r['cand']['aux']}, ensure_ascii=False))
    tmp = out / 'jobs.jsonl.tmp'
    tmp.write_text('\n'.join(lines) + ('\n' if lines else ''))
    os.replace(tmp, out / 'jobs.jsonl')
    print(len(lines))


def verdicts(unit):
    """{job: row} from the checker's rows (last row per job)."""
    p = C2 / 'check' / unit / 'rows.jsonl'
    rows = {}
    if p.exists():
        for l in p.read_text().splitlines():
            if l.strip():
                r = json.loads(l)
                rows[r['job']] = r
    return rows


def unit_results(unit, test_ids):
    rows = verdicts(unit)
    per = defaultdict(list)
    st = Counter()
    recs = []
    solved_cell = Counter()
    toks, fins = [], Counter()
    pending = 0
    for r in gen_records(unit):
        recs.append({k: r.get(k) for k in ('forced', 'finish', 'extract')})
        st[r['extract']] += 1
        toks.append(r['n_tokens'])
        fins[r['finish']] += 1
        ok = False
        if r['cand']:
            row = rows.get(job_id(unit, r['id'], L2.cand_hash(r['cand'])))
            if row is None:
                pending += 1
            else:
                ok = row.get('result') == 'pass' and not row.get('sorry')
        if ok:
            solved_cell['cut' if r.get('finish') == 'length' else 'complete'] += 1
        per[r['id']].append(ok)
    solved = {i: any(v) for i, v in per.items() if i in test_ids}
    samples_per_ob = Counter(len(v) for v in per.values())
    res = Counter(r.get('result') for r in rows.values())
    info = {'samples': sum(st.values()), 'obligations_generated': len(per),
            'samples_per_obligation': dict(samples_per_ob), 'extraction': dict(st),
            'mean_tokens': round(sum(toks) / max(1, len(toks))),
            'hit_token_limit': round(fins.get('length', 0) / max(1, sum(fins.values())), 4),
            'distinct_candidates_checked': len(rows), 'check_results': dict(res), 'checks_pending': pending,
            'prefix_error_rows': sum(1 for r in rows.values() if r.get('prefix_error')),
            'prefix_error_jobs': sorted(j for j, r in rows.items() if r.get('prefix_error')),
            'prefix_timeout_rows': sum(1 for r in rows.values() if r.get('result') == 'prefix_timeout'),
            'sorry_rows': sum(1 for r in rows.values() if r.get('sorry')),
            'budget': dict(budget_stats(recs), passing_samples_by_cut=dict(solved_cell))}
    return solved, info


def stage_rates(solved, test_by_stage):
    return {s: (sum(solved.get(i, False) for i in ids) / len(ids) if ids else None) for s, ids in test_by_stage.items()}


def stage_avg(solved, test_by_stage):
    r = [v for v in stage_rates(solved, test_by_stage).values() if v is not None]
    return sum(r) / len(r)


def pooled(solved, ids):
    """Pooled pass rate over ids; None when ids is empty (e.g. a stratified sample with no trivial obligations)."""
    return sum(solved.get(i, False) for i in ids) / len(ids) if ids else None


def boot(a, b, test_by_stage, n=10000, seed=0, stage_average=True):
    """Stage-stratified paired bootstrap over obligations of (a - b); unsolved/missing count as 0."""
    rng = random.Random(seed)
    stages = {s: v for s, v in test_by_stage.items() if v}
    d = {i: int(a.get(i, False)) - int(b.get(i, False)) for v in stages.values() for i in v}

    def stat(sample):
        if stage_average:
            r = [sum(d[i] for i in v) / len(v) for v in sample.values()]
            return sum(r) / len(r)
        allv = [d[i] for v in sample.values() for i in v]
        return sum(allv) / len(allv)
    point = stat(stages)
    vals = sorted(stat({s: [rng.choice(v) for _ in v] for s, v in stages.items()}) for _ in range(n))
    return point, vals[int(0.025 * n)], vals[int(0.975 * n) - 1]


def complete(unit):
    return (C2 / 'done' / f'gen.{unit}').exists() and (C2 / 'done' / f'check.{unit}').exists()


def cmd_status():
    ts = json.loads((C2 / 'prep' / 'test_sets.json').read_text())
    tb = ts['test_by_stage']
    test_ids = {i for v in tb.values() for i in v}
    for u in all_units():
        if not (C2 / 'gens' / u).exists():
            continue
        solved, info = unit_results(u, test_ids)
        print(f"{u}: gen {info['obligations_generated']}/{len(test_ids)}{' done' if (C2 / 'done' / f'gen.{u}').exists() else ''}, "
              f"checked {info['distinct_candidates_checked']} (pending {info['checks_pending']})"
              f"{' done' if (C2 / 'done' / f'check.{u}').exists() else ''}, solved {sum(solved.values())}, "
              f"pass@8 pooled-so-far {sum(solved.values()) / len(test_ids):.3f}")
    for b in BASES:
        p = C2 / 'adapters' / SHORT[b] / 'state.json'
        if p.exists():
            print(f"{SHORT[b]} B6-train: {json.loads(p.read_text())['log']}")


def cmd_best():
    ts = json.loads((C2 / 'prep' / 'test_sets.json').read_text())
    tb = ts['test_by_stage']
    test_ids = {i for v in tb.values() for i in v}
    score = {}
    for b in BASES:
        v = []
        for a, m in FROZEN:
            u = unit_name(b, a, m)
            if complete(u):
                v.append(stage_avg(unit_results(u, test_ids)[0], tb))
        score[b] = max(v) if v else -1
    order = sorted(BASES, key=lambda b: -score[b])
    print(' '.join(order))
    (C2 / 'best_base.json').write_text(json.dumps({'order': order, 'score': score}, indent=1))


def gpu_minutes(log):
    """Minutes of a GPU unit from its driver log lines 'UNIT <name> start|end <epoch>' (c2_queue.sh)."""
    return None


def cmd_report(final=False):
    obs = load_obs()
    ts = json.loads((C2 / 'prep' / 'test_sets.json').read_text())
    tb = ts['test_by_stage']
    test_ids = [i for s in ts['stages'] for i in tb[s]]
    tset = set(test_ids)
    closed, base_rows = baseline_closed()
    triv = {i: i in closed for i in test_ids}
    times = json.loads((C2 / 'unit_times.json').read_text()) if (C2 / 'unit_times.json').exists() else {}
    rep = {'test_obligations': len(test_ids), 'stages': ts['stages'], 'test_set_sha256': ts['test_set_sha256'],
           'per_stage_n': {s: len(tb[s]) for s in ts['stages']}, 'units': {}, 'g1': {}, 'not_run': [],
           'baseline_trivial': {'source': 'C1 check/baseline/rows.jsonl (result closed)', 'n_trivial': sum(triv.values()),
                                'n_nontrivial': len(test_ids) - sum(triv.values()),
                                'test_results': dict(Counter(base_rows.get(i, 'missing') for i in test_ids)),
                                'trivial_ids': sorted(i for i in test_ids if triv[i])},
           'sampling': {'n': N_SAMPLES, 'temperature': 0.6, 'top_p': 0.95, 'max_tokens': 8192,
                        'max_prompt_tokens': 4096}, 'unit_times': times}
    bud = json.loads((C2 / 'budget.json').read_text()) if (C2 / 'budget.json').exists() else None
    if bud:   # re-scoped run (c2_scope.py, c2_scoped_queue.sh): per-sample token budget instead of max_tokens
        rep['sampling'] = dict(rep['sampling'], max_tokens=None, think_budget=bud['think_budget'],
                               answer_budget=bud['answer_budget'])
        rep['sample'] = {k: ts.get(k) for k in ('sample', 'parent_test_set_sha256', 'parent_n_test')}
    limit_txt = (f"at most {bud['think_budget']} reasoning tokens (reasoning still open at the budget is closed by a "
                 f"fixed sentence) and {bud['answer_budget']} answer tokens per sample" if bud
                 else 'at most 8192 generated tokens')
    for f in ('env.json', 'prep/prompt_stats.json', 'prep/prompt_hashes.json', 'prep/guard.json', 'best_base.json'):
        p = C2 / f
        if p.exists():
            d = json.loads(p.read_text())
            if f.endswith('prompt_hashes.json'):
                d = {k: v for k, v in d.items() if k != 'records'}
            if f.endswith('guard.json'):
                d = dict(d, raised_items=d['raised_items'][:50])
            rep[Path(f).stem] = d
    gtp = C2 / 'check' / 'gt' / 'summary.json'
    if gtp.exists():
        rows = verdicts('gt')
        rep['canary'] = {
            'summary': json.loads(gtp.read_text()),
            'gt_pass': sum(1 for j, r in rows.items() if j.startswith('gt|') and r.get('result') == 'pass' and not r.get('sorry')),
            'gt_total': sum(1 for j in rows if j.startswith('gt|')),
            'gt_not_pass': sorted(j.split('|', 1)[1] for j, r in rows.items() if j.startswith('gt|') and not (r.get('result') == 'pass' and not r.get('sorry'))),
            'neg_sorry_passed': sum(1 for j, r in rows.items() if j.startswith('neg_sorry|') and r.get('result') == 'pass' and not r.get('sorry')),
            'neg_sorry_total': sum(1 for j in rows if j.startswith('neg_sorry|')),
            'neg_done_passed': sum(1 for j, r in rows.items() if j.startswith('neg_done|') and r.get('result') == 'pass' and not r.get('sorry')),
            'neg_done_total': sum(1 for j in rows if j.startswith('neg_done|')),
            'aux_gt_pass': sum(1 for j, r in rows.items() if j.startswith('aux_gt|') and r.get('result') == 'pass' and not r.get('sorry')),
            'aux_gt_total': sum(1 for j in rows if j.startswith('aux_gt|')),
            'prefix_error_rows': sum(1 for r in rows.values() if r.get('prefix_error'))}
    solved_by = {}
    lines = ['| base | arm | context | ' + ' | '.join(s.replace('lean-formal-reasoning-program', 'lfrp') for s in ts['stages'])
             + ' | stage avg | pooled | non-trivial | trivial | candidates checked | reasoning forced | answer cut | '
             'whole output cut | mean tokens | GPU min |',
             '|---' * (len(ts['stages']) + 13) + '|']
    for b in BASES:
        for arm, mode in FROZEN + [('B6', m) for m in B6_MODES]:
            u = unit_name(b, arm, mode)
            if not (C2 / 'gens' / u).exists():
                rep['not_run'].append(u)
                continue
            solved, info = unit_results(u, tset)
            if info['obligations_generated'] == 0:   # stopped before its first chunk: no row, listed as not run
                rep['not_run'].append(u + ' (started, stopped before any output)')
                continue
            ok = complete(u) and info['obligations_generated'] == len(test_ids) and info['checks_pending'] == 0
            solved_by[u] = solved if ok else None
            nt = [i for i in test_ids if not triv[i]]
            rec = dict(info, complete=ok, pass8_stage_avg=stage_avg(solved, tb), pass8_pooled=pooled(solved, test_ids),
                       pass8_nontrivial=pooled(solved, nt),
                       pass8_trivial=pooled(solved, [i for i in test_ids if triv[i]]),
                       solved=sum(solved.values()), per_stage=stage_rates(solved, tb),
                       per_stage_solved={s: sum(solved.get(i, False) for i in tb[s]) for s in ts['stages']},
                       gpu_minutes=times.get(u, {}).get('minutes'))
            rec.pop('prefix_error_jobs', None)
            rep['units'][u] = rec
            f3 = lambda x: '–' if x is None else f'{x:.3f}'
            pc = lambda x: '–' if x is None else f'{x:.1%}'
            bs = info['budget']
            lines.append(f"| {SHORT[b]} | {arm} | {mode} | " + ' | '.join(f3(rec['per_stage'][s]) for s in ts['stages'])
                         + f" | {f3(rec['pass8_stage_avg'])} | {f3(rec['pass8_pooled'])} | {f3(rec['pass8_nontrivial'])} | "
                         f"{f3(rec['pass8_trivial'])} | {info['distinct_candidates_checked']} | {pc(bs['reasoning_forced'])} | "
                         f"{pc(bs['answer_cut'])} | {pc(bs['generation_cut'])} | {info['mean_tokens']} | "
                         f"{rec['gpu_minutes']} |" + ('' if ok else ' (INCOMPLETE)'))
        tu = unit_name(b, 'B6-train')
        p = C2 / 'adapters' / SHORT[b] / 'done.json'
        rep['units'][tu] = {'trained': p.exists(), 'train': json.loads(p.read_text()) if p.exists() else None,
                            'gpu_minutes': times.get(tu, {}).get('minutes')}
        if not p.exists():
            rep['not_run'].append(tu)
    g1lines, any_pass = [], False
    for b in BASES:
        fz = {f'{a}:{m}': solved_by.get(unit_name(b, a, m)) for a, m in FROZEN}
        b6 = {m: solved_by.get(unit_name(b, 'B6', m)) for m in B6_MODES}
        fz = {k: v for k, v in fz.items() if v is not None}
        b6 = {k: v for k, v in b6.items() if v is not None}
        if len(fz) < 2 or not b6:
            rep['g1'][SHORT[b]] = {'decided': False, 'frozen_arms': sorted(fz), 'b6_modes': sorted(b6)}
            g1lines.append(f'- {SHORT[b]}: G1 not decided (frozen arms complete: {sorted(fz)}, B6 modes complete: {sorted(b6)})')
            continue
        best_f = max(fz, key=lambda k: stage_avg(fz[k], tb))
        best_6 = max(b6, key=lambda k: stage_avg(b6[k], tb))
        d, lo, hi = boot(b6[best_6], fz[best_f], tb)
        dp, lop, hip = boot(b6[best_6], fz[best_f], tb, stage_average=False)
        same = {}
        for m, a in (('curated', 'B0:curated'), ('retrieved', 'B1:retrieved')):
            if m in b6 and a in fz:
                same[m] = dict(zip(('difference', 'lo', 'hi'), boot(b6[m], fz[a], tb)))
        ok = d >= G1_MARGIN
        any_pass |= ok
        rep['g1'][SHORT[b]] = {'decided': True, 'best_frozen': best_f, 'best_b6_mode': best_6,
                               'difference_stage_avg': d, 'ci95_stage_avg': [lo, hi],
                               'difference_pooled': dp, 'ci95_pooled': [lop, hip], 'same_mode': same, 'passes': ok,
                               'ci_lower_above_margin': lo >= G1_MARGIN}
        g1lines.append(f"- {SHORT[b]}: B6 ({best_6}) minus {best_f} = {d * 100:+.1f} points (stage average), 95% "
                       f"interval [{lo * 100:+.1f}, {hi * 100:+.1f}]; pooled {dp * 100:+.1f} [{lop * 100:+.1f}, {hip * 100:+.1f}]: "
                       f"{'PASSES' if ok else 'does not pass'} (needs +10.0)")
    decided = any(v.get('decided') for v in rep['g1'].values())
    rep['g1_passes'] = any_pass if decided else None
    rep['final'] = final
    rep['generated_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    out = C2 / 'commit'
    out.mkdir(exist_ok=True)
    (out / 'c2_report.json').write_text(json.dumps(rep, indent=1, default=str))
    md = ['# C2 results table (generated by c2_units.py report)', '',
          f"{len(test_ids)} test obligations, {len(ts['stages'])} stages; pass@{N_SAMPLES} without repair, temperature "
          f"0.6, top-p 0.95, {limit_txt}.", '',
          f"Trivial = closed by C1's baseline tactic list (C1 baseline checker rows): "
          f"{rep['baseline_trivial']['n_trivial']} of {len(test_ids)}; non-trivial = the rest. Reasoning forced: share of "
          f"samples whose reasoning was still open at the reasoning budget (closed by the forcing sentence). Answer cut: "
          f"share whose answer ended at the answer budget. Whole output cut: share ending at max_tokens (runs without a "
          f"budget). '–' = not applicable.", '',
          '## pass@8 per stage, base and arm', ''] + lines + ['', '## Gate G1', ''] + g1lines + [
          '', f"Gate G1: {'passed' if any_pass else ('not passed' if decided else 'not decided')}",
          '', 'Not run: ' + (', '.join(rep['not_run']) or 'none')]
    (out / 'c2_table.md').write_text('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'jobs':
        cmd_jobs(sys.argv[2])
    elif c == 'status':
        cmd_status()
    elif c == 'best':
        cmd_best()
    elif c == 'report':
        cmd_report(final='--final' in sys.argv)

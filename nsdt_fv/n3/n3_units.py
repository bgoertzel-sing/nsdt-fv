#!/usr/bin/env python3
"""N3 bookkeeping on the pod (N2's n2_units.py for the N3 run root ~/n3/run; units found in ~/n3/run/gens).

  n3_units.py jobs <unit>       gens/<unit>/chunk_*.jsonl.gz -> check/<unit>/jobs.jsonl: one job per distinct candidate of
                                an item (cand hash as C2), job fields from ~/n3/prep/items.json (N2's items)
  n3_units.py status            one line per unit: ids and samples generated, candidates, checks done (no outcomes)
  n3_units.py outcomes OUT      per-sample outcomes of every unit (no text): OUT/outcomes.jsonl.gz
                                {unit, id, k, finish, n_tokens, extract, cand, result, sorry, axioms, axioms_error,
                                check_s, prefix_error}; plus OUT/canary.json from the gt canary rows
"""
import gzip
import json
import os
import sys
from collections import Counter
from pathlib import Path

HOME = Path(os.path.expanduser('~'))
N3 = Path(os.environ.get('N3', HOME / 'n3'))
R = N3 / 'run'
sys.path.insert(0, str(HOME / 'c3' / 'bin'))
import c2_lib as L2  # noqa: E402

STD_AXIOMS = {'propext', 'Classical.choice', 'Quot.sound'}


def units():
    return sorted(p.name for p in (R / 'gens').iterdir() if p.is_dir()) if (R / 'gens').exists() else []


def gen_records(unit):
    for f in sorted((R / 'gens' / unit).glob('chunk_*.jsonl.gz')):
        for line in gzip.open(f, 'rt'):
            yield json.loads(line)


def rows(path):
    out = {}
    if Path(path).exists():
        for l in open(path):
            if l.strip():
                try:
                    r = json.loads(l)
                except json.JSONDecodeError:
                    continue
                out[r['job']] = r
    return out


def cmd_jobs(unit):
    items = json.loads((N3 / 'prep' / 'items.json').read_text())
    out = R / 'check' / unit
    out.mkdir(parents=True, exist_ok=True)
    seen, lines = set(), []
    for r in gen_records(unit):
        if not r['cand']:
            continue
        j = f"{unit}|{r['id']}|{L2.cand_hash(r['cand'])}"
        if j in seen:
            continue
        seen.add(j)
        it = items[r['id']]
        job = {f: it[f] for f in ('snapshot', 'file', 'prefix_len', 'statement', 'decl_end', 'standalone', 'thm_name')}
        job.update(job=j, kind='cand', proof=r['cand']['proof'], aux=r['cand']['aux'])
        lines.append(json.dumps(job, ensure_ascii=False))
    tmp = out / 'jobs.jsonl.tmp'
    tmp.write_text('\n'.join(lines) + ('\n' if lines else ''))
    os.replace(tmp, out / 'jobs.jsonl')
    print(len(lines))


def cmd_status():
    for u in units():
        ids, k, cands = set(), 0, set()
        for r in gen_records(u):
            ids.add(r['id'])
            k += 1
            if r['cand']:
                cands.add((r['id'], L2.cand_hash(r['cand'])))
        rr = rows(R / 'check' / u / 'rows.jsonl')
        print(f"{u}: {len(ids)} ids, {k} samples, {len(cands)} candidates, {len(rr)} checked"
              f"{' GEN-DONE' if (R / 'done' / f'gen.{u}').exists() else ''}"
              f"{' CHECK-DONE' if (R / 'done' / f'check.{u}').exists() else ''}")


def cmd_outcomes(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / 'outcomes.jsonl.gz.tmp'
    n = Counter()
    with gzip.open(tmp, 'wt') as f:
        for u in units():
            rr = rows(R / 'check' / u / 'rows.jsonl')
            for r in gen_records(u):
                rec = {'unit': u, 'id': r['id'], 'k': r['k'], 'finish': r['finish'], 'n_tokens': r['n_tokens'],
                       'extract': r['extract'], 'cand': None, 'result': None}
                if r['cand']:
                    h = L2.cand_hash(r['cand'])
                    row = rr.get(f"{u}|{r['id']}|{h}")
                    rec['cand'] = h
                    if row is None:
                        rec['result'] = 'unchecked'
                    else:
                        rec.update(result=row.get('result'), sorry=row.get('sorry'), axioms=row.get('axioms'),
                                   axioms_error=row.get('axioms_error'), check_s=row.get('check_s'),
                                   prefix_error=bool(row.get('prefix_error')))
                f.write(json.dumps(rec) + '\n')
                n[u] += 1
    os.replace(tmp, out / 'outcomes.jsonl.gz')
    gt = rows(R / 'check' / 'gt' / 'rows.jsonl')
    by = Counter()
    bad = []
    for j, r in gt.items():
        kind = j.split('|')[0]
        ok = r.get('result') == 'pass' and not r.get('sorry')
        std = ok and r.get('axioms') is not None and set(r['axioms']) <= STD_AXIOMS
        by[(kind, 'pass' if ok else 'not_pass')] += 1
        by[(kind, 'solved_rule' if std else 'not_solved_rule')] += 1
        if kind == 'gt' and not std:
            bad.append({'job': j, 'result': r.get('result'), 'sorry': r.get('sorry'), 'axioms': r.get('axioms'),
                        'axioms_error': r.get('axioms_error'), 'error': (r.get('error') or '')[:200]})
    (out / 'canary.json').write_text(json.dumps({'counts': {f'{k}:{v}': c for (k, v), c in sorted(by.items())},
                                                 'gt_not_solved_by_rule': bad}, indent=1))
    print(json.dumps(dict(n)))


if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'jobs':
        cmd_jobs(sys.argv[2])
    elif c == 'status':
        cmd_status()
    elif c == 'outcomes':
        cmd_outcomes(sys.argv[2])

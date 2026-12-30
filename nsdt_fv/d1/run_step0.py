#!/usr/bin/env python3
"""D1 step 0 (design section 6): rescore P and H on whole theorems with redacted prompts and statement-only lookup, plus
H with its curated training context and the redacted file text. README.md is the runbook. No training code.

  python run_step0.py gen    --root DIR --snapshots DIR --adapters DIR --answer-cap N --obligations FILE      (pod, GPU)
  python run_step0.py jobs   --root DIR --items ~/n2/prep/items.json      -> DIR/check/jobs.jsonl for n2/n2_check.py
  python run_step0.py report --root DIR                                   reads DIR/check/rows.jsonl
  add --stub to all three for the dry run (no GPU, no Lean, invented check results, no verdict)

Item j is scored by P = N3's adapter after stage j-1 and H = the adapter after stage j."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __package__ in (None, ''):
    sys.path.insert(0, str(HERE.parents[1]))
from nsdt_fv.d1 import canary as C, common as Q, filters as F, leak as K, lookup as U  # noqa: E402
from nsdt_fv.d1 import prompts as P, view as V  # noqa: E402
import c2_lib as L2  # noqa: E402


def items_of(stages):
    """{stage: [id]}: whole-theorem gate items."""
    s = json.loads((HERE.parent / 'runs/N2/sets.json').read_text())
    return {j: s['sets']['test_whole']['ids'][s['stages'][j - 1]] for j in stages}, s['stages']


def stage_prompts(j, snap, ids, snapshots, manifest, deps, embed):
    """-> {'lookup': {id: messages}, 'curated': {...}}, guarded. deps: {id: [project names]} for the curated arm only."""
    d = Path(snapshots) / snap
    v = V.build_view(d, snap, manifest)
    emb = K.embedded_proofs(d)
    K.check_no_stage_proof(v['files'], v['texts'], emb)
    L = U.Lookup(v['files'], d, U.bge_embed() if embed else None)
    module, kept = {str(r): m for m, r in V.module_files(d).items()}, {x['name'] for x in L.decls if x['name']}
    by_name = {}
    for i, x in enumerate(L.decls):
        by_name.setdefault(x['name'], []).append(i)
    out, target = {'lookup': {}, 'curated': {}}, {}
    for i in ids:
        t, (rel, pos) = v['texts'][i], v['positions'][i]
        target[i] = (t['decl'], t['statement'])
        free = set(L.available(rel, pos))
        cur = [k for n in deps[i] for c in range(len(n.split('.')), 0, -1)
               for k in by_name.get('.'.join(n.split('.')[:c]), []) if k in free]
        for arm, ix in (('lookup', L.retrieve(t['statement'], rel, pos)), ('curated', cur)):
            out[arm][i] = P.proof_prompt(snap.split('@')[0], module[rel], t['statement'].rstrip(), L.render(ix),
                                         v['files'][rel][:pos])
    raw = C.raw_theorems(d, snap, manifest)
    for arm in out:
        P.guard(out[arm], v['texts'], kept, emb, scoring=target)
    said = C.prompt_canary(lambda p: P.guard(p, v['texts'], kept, emb, scoring=target), out['lookup'],
                           {k: r for k, r in raw.items() if k not in ids or len(ids) > 1}, d, seed=j)
    print(f'prompt canary {d.name}: {said}', flush=True)
    return out, v['texts']


def raw_deps(texts, ids):
    """Stub runs only: the identifiers of the proof stand in for C1's dependency list, which is on the pod."""
    return {i: sorted(set(F.IDENT.findall(texts[i]['statement'] + ' ' + texts[i]['proof']))) for i in ids}


def cmd_gen(a, cfg):
    c, root = cfg['step0'], Path(a.root)
    ids, stages = items_of(a.stages or c['stages'])
    ledger = Q.Ledger(root / 'gpu_ledger.json', c['max_gpu_hours'])
    cmd = [HERE / 'stub_gen.py' if a.stub else HERE.parent / 'c3' / 'c3_gen.py']
    manifest = V.load_manifest()
    obs = {}
    if a.obligations:
        for l in open(a.obligations):
            o = json.loads(l)
            obs[o['id']] = o['deps_project']
    for j, sid in ids.items():
        sid = sid[:a.limit] if a.limit else sid
        snap = stages[j - 1]
        if not a.obligations:                  # stub runs only, see main
            deps = raw_deps(V.build_view(Path(a.snapshots) / snap, snap, manifest)['texts'], sid)
        else:
            deps = {i: obs[i] for i in sid}
        prompts, texts = stage_prompts(j, snap, sid, a.snapshots, manifest, deps, a.embed)
        for s in c['training_seeds']:
            for arm, t, kind in (('P', j - 1, 'lookup'), ('H', j, 'lookup'), ('H_curated', j, 'curated')):
                ad = None if a.stub else Q.check_adapter(Path(a.adapters) / f'seed{s}' / f's{t:02d}')
                Q.generate(root, f'step0.stage{j}.s{s}.{arm}', {i: (texts[i]['decl'], prompts[kind][i]) for i in sid},
                           c['samples_per_item'], 100 * s + j, ad, cfg, ledger, cmd, a.answer_cap, a.lib_dir)
        print(f'stage {j}: done, {ledger.d["seconds"] / 3600:.3f} GPU-hours so far', flush=True)


def units(root):
    return sorted(p.name for p in (Path(root) / 'gens').glob('step0.*'))


def cmd_jobs(a, cfg):
    """One check job per distinct candidate (as n3_units.py jobs)."""
    root, items = Path(a.root), json.loads(Path(a.items).read_text()) if a.items else {}
    jobs = {}
    for u in units(root):
        for (i, _), r in Q.read_samples(root / 'gens' / u).items():
            if r['cand']:
                key = f"{i}|{L2.cand_hash(r['cand'])}"
                it = items.get(i, {}) if a.stub else items[i]
                jobs[key] = {**{f: it.get(f) for f in ('snapshot', 'file', 'prefix_len', 'statement', 'decl_end',
                                                       'standalone', 'thm_name')},
                             'job': key, 'kind': 'cand', 'proof': r['cand']['proof'], 'aux': r['cand']['aux']}
    out = root / 'check'
    out.mkdir(exist_ok=True)
    (out / 'jobs.jsonl').write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in jobs.values()))
    if a.stub:
        (out / 'rows.jsonl').write_text(''.join(json.dumps(dict(
            job=k, result='pass' if int(hashlib.sha256(k.encode()).hexdigest(), 16) % 3 == 0 else 'fail', sorry=False,
            axioms=[])) + '\n' for k in jobs))
    print(f'{len(jobs)} check jobs in {out}/jobs.jsonl')


def solved(row):
    return (row['result'] == 'pass' and not row.get('sorry') and not row.get('axioms_error')
            and set(row.get('axioms') or []) <= F.STD_AXIOMS)


def checker_canary(path):
    """N2's known answers through the checker (n2/prep/gt_jobs.jsonl): every human proof passes, no planted 'sorry', 'done'
    or axiom case counts as solved. -> list of problems."""
    if not Path(path).exists():
        return ['checker canary not run']
    rows = [json.loads(l) for l in open(path)]
    kinds = {r['job'].split('|')[0] for r in rows}
    out = [f'no {k} rows' for k in ('gt', 'neg_sorry', 'neg_done', 'neg_axiom') if k not in kinds]
    for r in rows:
        neg = r['job'].startswith('neg_')
        if (neg and solved(r)) or (not neg and r['result'] != 'pass'):
            out.append(r['job'])
    return out


def interval(diff, stage, cluster, draws, seed):
    """Mean difference in points, 95% bootstrap interval: clusters (modules) resampled within each stage."""
    import numpy as np
    rng, tot = np.random.default_rng(seed), 0
    num = den = np.zeros(draws)
    for j in sorted(set(stage)):
        cl = sorted({c for c, k in zip(cluster, stage) if k == j})
        s = np.array([sum(d for d, c, k in zip(diff, cluster, stage) if k == j and c == x) for x in cl], float)
        n = np.array([sum(1 for c, k in zip(cluster, stage) if k == j and c == x) for x in cl], float)
        w = rng.multinomial(len(cl), [1 / len(cl)] * len(cl), size=draws)
        num, den, tot = num + w @ s, den + w @ n, tot + len(cl)
    lo, hi = np.percentile(100 * num / den, [2.5, 97.5])
    return dict(items=len(diff), modules=tot, difference=100 * sum(diff) / len(diff), low=float(lo), high=float(hi))


def cmd_report(a, cfg):
    c, root = cfg['step0'], Path(a.root)
    ids, stages = items_of(c['stages'])
    module = {m['id']: m['module'] for m in V.load_manifest()}
    rows = {r['job']: r for r in map(json.loads, open(root / 'check' / 'rows.jsonl'))}
    cell, missing = {}, 0
    for u in units(root):
        _, sj, s, arm = u.split('.')
        for (i, _), r in Q.read_samples(root / 'gens' / u).items():
            k = (int(sj[5:]), i, int(s[1:]), arm)
            row = rows.get(f"{i}|{L2.cand_hash(r['cand'])}") if r['cand'] else None
            missing += bool(r['cand']) and row is None
            cell[k] = cell.get(k, False) or bool(row and solved(row))
    want = [(j, i, s, arm) for j in ids for i in ids[j] for s in c['training_seeds'] for arm in c['arms']]
    complete = not missing and all(k in cell for k in want)
    have = sorted({(j, i) for j, i, _, _ in cell if all((j, i, s, x) in cell for s in c['training_seeds'] for x in c['arms'])})
    mean = lambda j, i, arm: sum(cell[(j, i, s, arm)] for s in c['training_seeds']) / len(c['training_seeds'])  # noqa: E731
    out = dict(stub=a.stub, complete=complete, unchecked_candidates=missing, items=len(have),
               solved_percent={x: 100 * sum(mean(j, i, x) for j, i in have) / len(have) for x in c['arms']})
    for name, x, y in (('H-P', 'H', 'P'), ('H_curated-P', 'H_curated', 'P'), ('H_curated-H', 'H_curated', 'H')):
        for lab, keep in (('all', have), ('without ' + ','.join(c['exclude_check']),
                                          [(j, i) for j, i in have if stages[j - 1] not in c['exclude_check']])):
            if keep:
                out[f'{name} {lab}'] = interval([mean(j, i, x) - mean(j, i, y) for j, i in keep], [j for j, _ in keep],
                                                [module[i] for _, i in keep], c['bootstrap_draws'], c['bootstrap_seed'])
    bad = [] if a.stub else checker_canary(root / 'check_gt' / 'rows.jsonl')
    out['checker_canary_problems'] = bad[:20]
    if a.stub or not complete or bad:
        out['verdict'] = 'none: ' + ('stub run' if a.stub else 'checker canary failed' if bad else 'run not complete')
    else:
        out['verdict'] = 'go' if all(v['low'] > 0 for k, v in out.items() if k.startswith('H-P ')) else 'stop'
    Q.write_json(root / 'report.json', out)
    print(json.dumps(out, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=('gen', 'jobs', 'report'))
    ap.add_argument('--root', required=True)
    ap.add_argument('--snapshots')
    ap.add_argument('--adapters')
    ap.add_argument('--obligations', help='~/c1/stream/obligations.jsonl (dependency names for the curated arm)')
    ap.add_argument('--items', help='~/n2/prep/items.json')
    ap.add_argument('--answer-cap', type=int)
    ap.add_argument('--stub', action='store_true')
    ap.add_argument('--no-embed', dest='embed', action='store_false', help='stub runs only')
    ap.add_argument('--limit', type=int, help='stub runs only: items per stage')
    ap.add_argument('--stages', type=int, nargs='+', help='stub runs only')
    ap.add_argument('--lib-dir', default=str(HERE.parent / 'c2'))
    a = ap.parse_args(argv)
    if a.cmd == 'gen' and not a.stub and not (a.obligations and a.adapters):
        raise Q.Refused('--obligations and --adapters are required')
    if not a.stub and (a.limit or a.stages or not a.embed):
        raise Q.Refused('--limit, --stages and --no-embed are for stub runs only')
    cfg, root = Q.load_config(), Path(a.root)
    root.mkdir(parents=True, exist_ok=True)
    kind, want = root / 'RUN_KIND', f'step0 stub={a.stub}'
    if kind.exists() and kind.read_text() != want:
        raise Q.Refused(f'{root} belongs to another kind of run ({kind.read_text()})')
    kind.write_text(want)
    try:
        dict(gen=cmd_gen, jobs=cmd_jobs, report=cmd_report)[a.cmd](a, cfg)
    except (Q.BudgetSpent, Q.Stopped) as e:
        print(f'STOPPED: {e}', flush=True)
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())

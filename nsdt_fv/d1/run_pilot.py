#!/usr/bin/env python3
"""D1 yield pilot (design section 6). README.md is the runbook. Stages of the config, in order; every finished unit and
statement is kept, so a restart continues. Generation only: no training code.

  python run_pilot.py --root DIR --snapshots DIR --adapters DIR --answer-cap N --lean repl      (pod)
  python run_pilot.py --root DIR --snapshots DIR --answer-cap N --stub [--limit K] --lean file   (dry run: no GPU, needs a built project)

Order: canaries first (they refuse the run), then per stage and training seed: conjectures, statement filters, proofs, proof
checks. report.json is rewritten after every stage; its verdict is only given for a complete, non-stub run."""
import argparse
import random
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __package__ in (None, ''):
    sys.path.insert(0, str(HERE.parents[1]))
from nsdt_fv.d1 import canary as C, common as Q, filters as F, leak as K, leanenv as E, lookup as U  # noqa: E402
from nsdt_fv.d1 import prompts as P, view as V  # noqa: E402



class Stage:
    """The view, lookup, prompts' ingredients and Lean environment of one stage."""

    def __init__(self, j, a, cfg, manifest):
        import json
        stages = json.loads((HERE.parent / 'runs/N2/sets.json').read_text())['stages']
        self.j, self.snap, self.cfg = j, stages[j - 1], cfg
        self.repo = self.snap.split('@')[0]
        self.dir = Path(a.snapshots) / self.snap
        self.view = V.build_view(self.dir, self.snap, manifest)
        self.texts, files = self.view['texts'], self.view['files']
        self.embedded = K.embedded_proofs(self.dir)
        K.check_no_stage_proof(files, self.texts, self.embedded)
        self.lookup = U.Lookup(files, self.dir, U.bge_embed() if a.embed else None)
        self.kept = {d['name'] for d in self.lookup.decls if d['name']}
        prev = self.repo + '@w1'
        self.old = set()
        if self.snap != prev:                       # names the project already had in its previous snapshot
            d = Path(a.snapshots) / prev
            self.old = {x['name'] for rel in map(str, V.module_files(d).values())
                        for x in V.X.parse_file((d / rel).read_text(encoding='utf-8', errors='replace'), rel)[1]}
        self.new = {d['name'] for d in self.lookup.decls if d['name'] and d['name'] not in self.old}
        self.canon = {F.canonical(s) for d in self.lookup.decls if d['kind'] == 'theorem'
                      for s in [C.as_dream(d['thm_stmt'])] if s}
        self.raw = C.raw_theorems(self.dir, self.snap, manifest)
        self.module = {str(r): m for m, r in V.module_files(self.dir).items()}
        self.scopes = {}

    def guard(self, prompts):
        P.guard(prompts, self.texts, self.kept, self.embedded)

    def conjectures(self, seed):
        n = self.cfg['proposals_per_stage_and_seed'] // self.cfg['samples_per_prompt']
        L, out = self.lookup, {}
        for k, i in enumerate(P.draw_seeds(L, P.new_seeds(L, self.old), n, f"{self.cfg['sample_seed']}-{self.j}-{seed}")):
            d = L.decls[i]
            ctx = L.render(L.retrieve(d['thm_stmt'], d['rel'], d['end'], exclude=(d['name'],)))
            out[f'{self.snap}|s{seed}|p{k:04d}'] = (i, P.conjecture_prompt(
                self.repo, self.module[d['rel']], U.entry(d), ctx, L.files[d['rel']][:d['start']]))
        return out

    def proof_prompt(self, stmt, i):
        L, d = self.lookup, self.lookup.decls[i]
        return P.proof_prompt(self.repo, self.module[d['rel']], stmt, L.render(L.retrieve(stmt, d['rel'], d['end'])),
                              L.files[d['rel']][:d['end']])

    def scope(self, i):
        """Scope commands of the seed's file up to the seed (view text: scope lines are untouched by the redaction)."""
        d = self.lookup.decls[i]
        return self.scopes.setdefault(i, E.scope(self.lookup.files[d['rel']], d['start']))


def make_lean(kind, st, cfg):
    extra = cfg['lean']['extra_imports'].get(st.snap, [])
    head = E.header(st.dir, extra)
    if kind == 'file':
        from nsdt_fv.d1.leanfile import LeanFile
        return LeanFile(st.dir, head)
    from nsdt_fv.d1.leanrepl import LeanRepl
    return LeanRepl(st.snap, head)


def run_canaries(st, lean, prompts, tools, skip, n):
    """L-f and the filter canary through the functions the run uses."""
    log = {'prompt': 'planted proof and statement refused, clean prompts pass'}
    log['prompt_embedded'] = C.prompt_canary(st.guard, prompts, st.raw, st.dir, st.cfg['sample_seed'])
    def at(item):
        lean.set_scope(E.scope((st.dir / item[4]).read_text(encoding='utf-8', errors='replace'), item[5]) if item else '')

    log['dream'] = C.dream_canary(lean, st.texts, st.raw, skip, st.cfg['sample_seed'], at=at)

    def statement_filter(s, item):
        at(item)
        return F.trivial(lean, s, tools[0]) or F.duplicate(lean, s, st.canon, set(), tools[1], tools[2])

    def proof_filter(s, proof, item):
        at(item)
        return F.trivial(lean, s, tools[0]) or F.check_proof(lean, s, proof, st.texts)

    def elaborates(s, item):
        at(item)
        return lean(F.by(s, 'sorry'), F.T_TACTIC)['ok']
    log['filter'] = C.filter_canary(statement_filter, proof_filter, st.raw, elaborates, st.cfg['sample_seed'], *n)
    lean.set_scope('')
    return log


def judge(st, lean, text, i, seen, tools, skip):
    """-> (statement or None, reason or None), in the design's order; the first reason counts."""
    s = F.parse_statement(text)
    if not s:
        return None, 'no single theorem statement'
    lean.set_scope(st.scope(i))
    why = F.elaborates(lean, s, st.new) or K.near_copy(s, st.texts) or F.restates(lean, s, st.texts, skip)
    return s, why or F.duplicate(lean, s, st.canon, seen, tools[1], tools[2]) or F.trivial(lean, s, tools[0])


def run_stage(st, a, cfg, full, ledger, gen):
    root, c = Path(a.root), st.cfg
    lean = make_lean(a.lean, st, full)
    lean.set_scope('')
    symm = full['lean']['symm_lemmas'].get(st.snap, [])
    for x in symm:
        if not lean(f'#check @{x}\n', F.T_LOOKUP)['ok']:
            raise F.ToolMissing(f'symmetry lemma {x} not found')
    tools = (*F.usable_tactics(lean), tuple(symm))
    skip = F.self_closing(lean, st.texts)
    found, names = F.lc_coverage(lean, st.texts)
    conj = {s: st.conjectures(s) for s in c['training_seeds']}
    allp = {i: m for d in conj.values() for i, (_, m) in d.items()}
    st.guard(allp)
    cpath = root / f'canary.stage{st.j}.json'
    if not cpath.exists():
        Q.write_json(cpath, run_canaries(st, lean, allp, tools, skip, a.canary_sizes))
    Q.write_json(root / f'stage{st.j}.info.json', dict(
        snapshot=st.snap, view=st.view['counts'], tactics=tools, lc_named=len(found), lc_tests=len(names),
        lc_unnamed=[n for n in names if n not in found], self_closing=sorted(skip), new_declarations=len(st.new)))
    log = Q.Log(root / f'statements.stage{st.j}.jsonl')
    seen = {r['canon'] for r in log.rows.values() if r.get('canon') and not r['reason']}
    for s in c['training_seeds']:
        adapter = None if a.stub else Q.check_adapter(Path(a.adapters) / f'seed{s}' / f's{st.j - 1:02d}')
        prompts = {i: (F.NAME, m) for i, (_, m) in conj[s].items()}
        out = gen(f'pilot.stage{st.j}.s{s}.conj', prompts, c['samples_per_prompt'], 1000 * st.j + s, adapter)
        for (pid, k), r in sorted(out.items()):
            key = f'{pid}|{k}'
            if key in log.rows:
                continue
            Q.stop_requested(root)
            i = conj[s][pid][0]
            stmt, why = judge(st, lean, r['answer'], i, seen, tools, skip)
            canon = F.canonical(stmt) if stmt else None
            log.add(key, seed=s, decl=i, statement=stmt, canon=canon, reason=why)
            if not why:
                seen.add(canon)
        keep = {k: r for k, r in log.rows.items() if r['seed'] == s and not r['reason']}
        if not keep:
            continue
        pp = {k: st.proof_prompt(r['statement'], r['decl']) for k, r in sorted(keep.items())}
        st.guard(pp)
        out = gen(f'pilot.stage{st.j}.s{s}.proof', {k: (F.NAME, m) for k, m in pp.items()}, c['attempts_per_statement'],
                  1000 * st.j + 500 + s, adapter)
        plog = Q.Log(root / f'proofs.stage{st.j}.jsonl')
        for (key, k), r in sorted(out.items()):
            if f'{key}|{k}' in plog.rows:
                continue
            Q.stop_requested(root)
            if not r['cand']:
                why = f"proof: {r['extract']}"
            elif r['cand']['aux'].strip():
                why = 'proof: helper declarations not allowed'
            else:
                lean.set_scope(st.scope(keep[key]['decl']))
                pf = r['cand']['proof'].strip()
                why = F.check_proof(lean, keep[key]['statement'], pf if pf.startswith((':=', '|')) else ':= ' + pf, st.texts)
            plog.add(f'{key}|{k}', reason=why, proof=(r['cand'] or {}).get('proof'))
    lean.close()


def stage_result(root, j, c):
    """Counts by the definitions in config.json. The near-duplicate cap is applied here, in key order: 3 per seed
    declaration and shape."""
    st, pr = Q.Log(Path(root) / f'statements.stage{j}.jsonl').rows, Q.Log(Path(root) / f'proofs.stage{j}.jsonl').rows
    proved, shapes, accepted, capped = {}, Counter(), [], 0
    for k, r in pr.items():
        if not r['reason']:
            proved.setdefault(k.rsplit('|', 1)[0], r['proof'])
    for k in sorted(proved):
        sh = (st[k]['decl'], F.shape(st[k]['statement']))
        shapes[sh] += 1
        if shapes[sh] > c['max_per_shape']:
            capped += 1
        else:
            accepted.append(dict(key=k, stage=j, statement=st[k]['statement'], proof=proved[k]))
    return dict(proposals=len(st), passed_statement_filters=sum(not r['reason'] for r in st.values()),
                attempts=len(pr), proved_statements=len(proved), over_shape_cap=capped, accepted=len(accepted),
                statement_losses=dict(Counter((r['reason'] or 'kept').split(':')[0] for r in st.values())),
                attempt_losses=dict(Counter(r['reason'] or 'passes' for r in pr.values())),
                yield_per_1000=1000 * len(accepted) / len(st) if st else None), accepted


def verdict(per, c, complete):
    """The section 6 stop rules. The reader's check of 60 dreams is done by a person afterwards."""
    n, a = sum(r['proposals'] for r in per.values()), sum(r['accepted'] for r in per.values())
    pooled = 1000 * a / n if n else None
    out = dict(pooled_yield=pooled, need=c['need_pooled_yield'], need_each_stage=c['need_stage_yield'], complete=complete)
    if not complete:
        return dict(out, verdict='none: run not complete')
    low = [j for j, r in per.items() if r['yield_per_1000'] < c['need_stage_yield']]
    if pooled < c['need_pooled_yield'] or low:
        return dict(out, verdict='stop', stages_below=low)
    return dict(out, verdict='go, if the reader finds at most '
                f"{c['reader_max_bad']} of {c['reader_sample']} trivial or restated")


def report(root, cfg, ledger, stub, limit):
    c, per, acc = cfg['pilot'], {}, []
    for j in c['stages']:
        if (Path(root) / f'statements.stage{j}.jsonl').exists():
            per[j], x = stage_result(root, j, c)
            acc += x
    done = all((Path(root) / f'stage{j}.done').exists() for j in c['stages'])
    full = done and not stub and all(per[j]['proposals'] == c['proposals_per_stage'] for j in c['stages'])
    rng = random.Random(c['sample_seed'])
    # for the reader: no stage, no yield, no key; the key file is separate
    pick = rng.sample(acc, min(len(acc), c['reader_sample']))
    Q.write_json(Path(root) / 'reader_sample.json', [dict(n=k, statement=x['statement']) for k, x in enumerate(pick, 1)])
    Q.write_json(Path(root) / 'reader_key.json', [dict(n=k, key=x['key']) for k, x in enumerate(pick, 1)])
    h = ledger.d['seconds'] / 3600
    r = dict(stub=stub, limit=limit, stages=per, **verdict(per, c, full), gpu_hours=h,
             accepted_per_gpu_hour=len(acc) / h if h else None, definitions=cfg['definitions'])
    Q.write_json(Path(root) / 'report.json', r)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--snapshots', required=True)
    ap.add_argument('--adapters')
    ap.add_argument('--answer-cap', type=int, required=True)
    ap.add_argument('--lean', choices=('repl', 'file'), default='repl',
                    help='file: plain lean on files, slow, needs only a built project')
    ap.add_argument('--stub', action='store_true', help='stub model: no GPU, no verdict')
    ap.add_argument('--no-embed', dest='embed', action='store_false', help='stub runs only: BM25 without embeddings')
    ap.add_argument('--limit', type=int, help='stub runs only: proposals per stage and seed')
    ap.add_argument('--stages', type=int, nargs='+', help='stub runs only')
    ap.add_argument('--canary-sizes', type=int, nargs=2, default=(10, 5), help='stub runs only')
    ap.add_argument('--gen-cmd', help='generator script (default: c3/c3_gen.py, or the stub)')
    ap.add_argument('--lib-dir', default=str(HERE.parent / 'c2'))
    a = ap.parse_args(argv)
    if not a.stub and (a.limit or a.stages or not a.embed or tuple(a.canary_sizes) != (10, 5)):
        raise Q.Refused('--limit, --stages, --no-embed, and --canary-sizes are for stub runs only')
    if not a.stub and not a.adapters:
        raise Q.Refused('--adapters is required')
    cfg = Q.load_config()
    if a.limit:
        cfg['pilot'].update(proposals_per_stage_and_seed=a.limit, proposals_per_stage=a.limit * 2)
    root = Path(a.root)
    kind = root / 'RUN_KIND'
    root.mkdir(parents=True, exist_ok=True)
    want = f'stub={a.stub} limit={a.limit}'
    if kind.exists() and kind.read_text() != want:
        raise Q.Refused(f'{root} belongs to another kind of run ({kind.read_text()})')
    kind.write_text(want)
    ledger = Q.Ledger(root / 'gpu_ledger.json', cfg['pilot']['max_gpu_hours'])
    cmd = [a.gen_cmd or (HERE / 'stub_gen.py' if a.stub else HERE.parent / 'c3' / 'c3_gen.py')]

    def gen(unit, prompts, n, seed, adapter):
        return Q.generate(root, unit, prompts, n, seed, adapter, cfg, ledger, cmd, a.answer_cap, a.lib_dir)
    manifest = V.load_manifest()
    try:
        for j in a.stages or cfg['pilot']['stages']:
            if (root / f'stage{j}.done').exists():
                continue
            Q.stop_requested(root)
            run_stage(Stage(j, a, cfg['pilot'], manifest), a, cfg['pilot'], cfg, ledger, gen)
            (root / f'stage{j}.done').write_text('')
            report(root, cfg, ledger, a.stub, a.limit)
    except (Q.BudgetSpent, Q.Stopped) as e:
        print(f'STOPPED: {e}', flush=True)
        report(root, cfg, ledger, a.stub, a.limit)
        return 3
    r = report(root, cfg, ledger, a.stub, a.limit)
    print(f"pooled yield {r['pooled_yield']}; verdict: {r['verdict']}; GPU-hours {r['gpu_hours']:.3f}", flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())

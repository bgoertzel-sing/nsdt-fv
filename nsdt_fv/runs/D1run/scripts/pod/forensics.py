#!/usr/bin/env python3
"""D1run answer 3: where the pilot's zero comes from, read from the saved outputs only (CPU; nothing generated).

Parts (each writes <out>/<part>.stage<j>.json, or <out>/pace.json, <out>/samples.json):
  parse  : losses per filter, stage and seed; kinds of 'no single theorem statement' (mirrors filters.parse_statement)
  elab   : 'does not elaborate' statements re-elaborated (same scope, same 'by sorry' command, same timeout) -> first error
  proof  : the proof attempts re-checked as run_pilot.run_stage does (same text, same timeout) -> first error, cut-offs
  canary : the 'real' filter-canary theorems (project theorems with their own proofs) through the same proof check again
  pace   : step 0 and pilot: samples, seconds per sample per unit, prompt and answer lengths (no Lean)
  sample : 10 rejected proposals and 10 failed attempts per stage, fixed seeds (model output only)
Filters, thresholds and prompts are not changed: the run's code (7cadce8, ~/d1s0) is imported and called as it is.

  cd ~/d1s0; C1=~/d1/c1env C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1s0/nsdt_fv/n2 \
    CUDA_VISIBLE_DEVICES= ~/c2/venv/bin/python forensics.py <part> [--stage J] [--out DIR]
"""
import argparse
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

CODE = Path.home() / 'd1s0'
sys.path.insert(0, str(CODE))
from nsdt_fv.d1 import common as Q, filters as F, view as V, canary as C, leanenv as E  # noqa: E402
from nsdt_fv.d1 import run_pilot as RP  # noqa: E402
from nsdt_fv.data.extract import statement_core, find_body_start  # noqa: E402

PILOT = Path.home() / 'd1' / 'pilot'
SNAP = Path.home() / 'd1' / 'snap'
SEED = 20261230


def rows(path):
    out = {}
    for line in open(path, encoding='utf-8'):
        r = json.loads(line)
        out[r['key']] = r
    return out


def conj_gens(j):
    g = {}
    for s in (1, 2):
        for (pid, k), r in Q.read_samples(PILOT / 'gens' / f'pilot.stage{j}.s{s}.conj').items():
            g[f'{pid}|{k}'] = r
    return g


def stage_obj(j):
    a = argparse.Namespace(snapshots=str(SNAP), embed=True, stub=False)
    return RP.Stage(j, a, Q.load_config()['pilot'], V.load_manifest())


DECL = re.compile(r'^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable|nonrec|partial|unsafe)\s+)*'
                  r'(theorem|lemma|def|example|abbrev|instance|structure|inductive|class|opaque|axiom)\b(\s+[^\s:({\[⦃]+)?', re.M)


def parse_kind(rec, seed_name):
    """Why parse_statement refused this proposal (one kind per proposal; first matching row wins)."""
    ans = rec.get('answer') or ''
    tail = ans.split('</think>')[-1]
    if not tail.strip():
        return 'empty answer'
    if str(rec.get('finish')) == 'length':
        return 'cut off at the token limit'
    m = re.search(r'```(?:lean4?)?\s*\n(.*?)```', tail, re.S)
    body = m.group(1) if m else tail
    core = statement_core(body.strip())
    decls = DECL.findall(core)
    if not m and not decls:
        return 'prose, no Lean declaration'
    if not decls:
        return 'code block without a declaration'
    counted = [d[0] for d in decls if d[0] in ('theorem', 'lemma', 'def', 'example')]
    if len(counted) > 1:
        return 'several declarations (' + '+'.join(sorted(set(counted))) + ')'
    mm = re.match(r"theorem\s+[^\s:({\[⦃]+", core)
    if not mm:
        kw, name = decls[0][0], (decls[0][1] or '').strip()
        copy = ', the seed declaration re-stated' if seed_name and name and seed_name.split('.')[-1] == name.split('.')[-1] else ''
        if kw == 'theorem':
            return 'theorem not at the start (attribute, modifier or text before it)'
        return kw + ' instead of theorem' + copy
    b = find_body_start(core, mm.end())
    sig = core[mm.end():b].strip()
    if ':' not in sig:
        return 'theorem without a type'
    if F.BANNED.search(sig):
        return 'banned word in the signature'
    return 'other'


def part_parse(j, out):
    st_rows, gens = rows(PILOT / f'statements.stage{j}.jsonl'), conj_gens(j)
    st = stage_obj(j)
    mism = 0                       # structure check: reconstructed seeds = the run's (prompt id -> declaration index)
    for s in (1, 2):
        conj = st.conjectures(s)
        for key, r in st_rows.items():
            if r['seed'] == s:
                mism += conj[key.rsplit('|', 1)[0]][0] != r['decl']
    loss, kinds, finish, per, disagree = defaultdict(Counter), defaultdict(Counter), Counter(), {}, 0
    for key, r in st_rows.items():
        loss[r['seed']][r['reason'] or 'kept'] += 1
        g = gens[key]
        finish[str(g.get('finish'))] += 1
        if (F.parse_statement(g['answer']) is None) != (r['reason'] == 'no single theorem statement'):
            disagree += 1
        if r['reason'] == 'no single theorem statement':
            k = parse_kind(g, st.lookup.decls[r['decl']]['name'])
            kinds[r['seed']][k] += 1
            per[key] = k
    seeds_kind = Counter(st.lookup.decls[r['decl']]['kind'] for r in st_rows.values())
    Q.write_json(out / f'parse.stage{j}.json', dict(
        stage=j, snapshot=st.snap, proposals=len(st_rows), samples_found=len(gens), seed_mismatch=mism,
        parse_disagree=disagree, losses_by_seed={str(s): dict(c) for s, c in sorted(loss.items())},
        losses_total=dict(sum(loss.values(), Counter())), sum_check=sum(sum(c.values()) for c in loss.values()),
        no_single_theorem_kinds_by_seed={str(s): dict(c) for s, c in sorted(kinds.items())},
        no_single_theorem_kinds=dict(sum(kinds.values(), Counter())), finish_all=dict(finish),
        seed_declaration_kinds=dict(seeds_kind),
        answer_tokens_mean=round(sum(int(g.get('n_tokens') or 0) for g in gens.values()) / max(1, len(gens)), 1),
        prompt_tokens_mean=round(sum(int(g.get('prompt_tokens') or 0) for g in gens.values()) / max(1, len(gens)), 1),
        reasoning_nonzero=sum(int(g.get('reasoning_chars') or 0) > 0 for g in gens.values()), per_key=per))


def ekind(errs):
    if not errs:
        return 'no error on recheck'
    e = errs[0]
    rules = [('timeout', r'^timeout|deterministic timeout|maximum recursion|heartbeat'),
             ('environment or import error', r'object file|unknown package|unknown module|imports fail|exit code|'
                                             r'could not resolve|file not found|no such file'),
             ('parse error', r'unexpected token|unexpected identifier|expected |unterminated|missing end|invalid syntax'),
             ('unknown identifier or constant', r'unknown (identifier|constant|namespace)'),
             ('invalid field / dot notation', r'invalid field|unknown field|invalid dotted|does not have a field'),
             ('type mismatch', r'type mismatch|application type mismatch'),
             ('failed to synthesize instance', r'failed to synthesize'),
             ('unsolved goals', r'unsolved goals'),
             ('function expected / too many arguments', r'function expected|too many (explicit )?arguments'),
             ('cannot infer / stuck metavariables', r"don't know how to synthesize|stuck|typeclass instance problem"),
             ('tactic failed', r'failed|made no progress|did not|could not|no goals|linarith|omega|not applicable|'
                               r'motive is not type correct|dependent elimination')]
    for name, rx in rules:
        if re.search(rx, e, re.I | re.S):
            return name
    return 'other Lean error'


def env_probe(lean):
    r = lean('#check Nat.succ_le_succ\n', F.T_LOOKUP)
    return dict(ok=r['ok'], errors=r['errors'][:2])


def part_elab(j, out):
    st = stage_obj(j)
    st_rows = rows(PILOT / f'statements.stage{j}.jsonl')
    lean = RP.make_lean('repl', st, Q.load_config())
    lean.set_scope('')
    probe = env_probe(lean)
    per, kinds, t0 = {}, defaultdict(Counter), time.time()
    for key, r in sorted(st_rows.items()):
        if r['reason'] != 'does not elaborate':
            continue
        lean.set_scope(st.scope(r['decl']))
        x = lean(F.by(r['statement'], 'sorry'), F.T_TACTIC)
        k = 'elaborates on recheck' if x['ok'] else ekind(x['errors'])
        kinds[r['seed']][k] += 1
        per[key] = dict(kind=k, first_error=(x['errors'] or [''])[0][:400], n_errors=len(x['errors']))
    lean.set_scope('')
    after = env_probe(lean)
    lean.close()
    Q.write_json(out / f'elab.stage{j}.json', dict(
        stage=j, env_probe_before=probe, env_probe_after=after, seconds=round(time.time() - t0),
        kinds_by_seed={str(s): dict(c) for s, c in kinds.items()}, kinds=dict(sum(kinds.values(), Counter())), per_key=per))


def part_proof(j, out):
    st = stage_obj(j)
    st_rows, pf_rows = rows(PILOT / f'statements.stage{j}.jsonl'), rows(PILOT / f'proofs.stage{j}.jsonl')
    gens = {}
    for s in (1, 2):
        d = PILOT / 'gens' / f'pilot.stage{j}.s{s}.proof'
        if d.exists():
            for (key, k), r in Q.read_samples(d).items():
                gens[f'{key}|{k}'] = r
    lean = RP.make_lean('repl', st, Q.load_config())
    lean.set_scope('')
    probe = env_probe(lean)
    per, kinds, t0 = {}, Counter(), time.time()
    for pkey, r in sorted(pf_rows.items()):
        srow, g = st_rows[pkey.rsplit('|', 1)[0]], gens[pkey]
        cut = str(g.get('finish')) == 'length'
        d = dict(run_reason=r['reason'], finish=g.get('finish'), n_tokens=g.get('n_tokens'), extract=g.get('extract'))
        if not g.get('cand'):
            k = 'no proof text (' + str(g.get('extract')) + ')' + (', cut off' if cut else '')
        elif r['reason'] != 'proof fails':
            k = 'refused by the run: ' + str(r['reason']) + (', cut off' if cut else '')
        else:
            pf = g['cand']['proof'].strip()
            pf = pf if pf.startswith((':=', '|')) else ':= ' + pf
            text = srow['statement'] + (' ' if pf.startswith(':=') else '\n') + pf + '\n'
            lean.set_scope(st.scope(srow['decl']))
            x = lean(text, F.T_PROOF)
            k = 'passes on recheck' if x['ok'] and not x['sorry'] else ('sorry' if x['ok'] else ekind(x['errors']))
            if cut:
                k = 'cut off at the token limit; Lean: ' + k
            d.update(first_error=(x['errors'] or [''])[0][:400], n_errors=len(x['errors']))
        d['kind'] = k
        kinds[k] += 1
        per[pkey] = d
    lean.set_scope('')
    after = env_probe(lean)
    lean.close()
    Q.write_json(out / f'proof.stage{j}.json', dict(stage=j, attempts=len(pf_rows), env_probe_before=probe,
                                                    env_probe_after=after, seconds=round(time.time() - t0),
                                                    kinds=dict(kinds), per_key=per))


def part_canary(j, out):
    """The 'real' rows of the run's filter canary again: trivial + check_proof just before the theorem, as run_canaries."""
    st = stage_obj(j)
    logged = json.loads((PILOT / f'canary.stage{j}.json').read_text())
    lean = RP.make_lean('repl', st, Q.load_config())
    lean.set_scope('')
    tools = F.usable_tactics(lean)
    byname = {it[0]: it for it in st.raw.values()}
    res = []
    for kind, decl, why in logged['filter']:
        if kind != 'real':
            continue
        it = byname[decl]
        s = C.as_dream(it[2])
        lean.set_scope(E.scope((st.dir / it[4]).read_text(encoding='utf-8', errors='replace'), it[5]))
        again = F.trivial(lean, s, tools[0]) or F.check_proof(lean, s, it[3], st.texts)
        res.append(dict(decl=decl, in_run=why, again=again))
    lean.close()
    Q.write_json(out / f'canary.stage{j}.json', dict(stage=j, logged_filter=logged['filter'], logged_dream=logged['dream'],
                                                     real_again=res))


def part_pace(out):
    cfg, res = Q.load_config(), {}
    for name, root in (('step0', Path.home() / 'd1s0' / 'step0'), ('pilot', PILOT)):
        led = json.loads((root / 'gpu_ledger.json').read_text())
        units = {}
        for unit, sec in led['units'].items():
            g = Q.read_samples(root / 'gens' / unit) if (root / 'gens' / unit).exists() else {}
            pt = [int(r.get('prompt_tokens') or 0) for r in g.values()]
            nt = [int(r.get('n_tokens') or 0) for r in g.values()]
            try:
                c = json.loads((root / 'cfg' / f'{unit}.json').read_text())
                import gzip
                n_prompts = sum(1 for _ in gzip.open(c['prompts'], 'rt'))
                planned = n_prompts * c['n']
            except Exception as e:                     # noqa: BLE001
                planned = f'unknown ({e})'
            units[unit] = dict(seconds=round(sec, 1), samples=len(g), planned_samples=planned,
                               s_per_sample=round(sec / len(g), 3) if g else None,
                               prompt_tokens_mean=round(sum(pt) / len(pt)) if pt else None,
                               prompt_tokens_max=max(pt) if pt else None,
                               answer_tokens_mean=round(sum(nt) / len(nt)) if nt else None,
                               answer_tokens_max=max(nt) if nt else None,
                               cut_off=sum(str(r.get('finish')) == 'length' for r in g.values()))
        tot = sum(u['samples'] for u in units.values())
        res[name] = dict(seconds=round(led['seconds'], 1), samples=tot,
                         s_per_sample=round(led['seconds'] / tot, 3) if tot else None, units=units)
    res['planned_s_per_sample'] = cfg.get('gpu_seconds_per_sample')
    Q.write_json(out / 'pace.json', res)


def part_sample(out):
    res = {}
    for j in (3, 4, 5):
        st_rows, gens = rows(PILOT / f'statements.stage{j}.jsonl'), conj_gens(j)
        P = json.loads((out / f'parse.stage{j}.json').read_text())['per_key']
        ef = out / f'elab.stage{j}.json'
        EL = json.loads(ef.read_text())['per_key'] if ef.exists() else {}
        rej = sorted(k for k, r in st_rows.items() if r['reason'])
        props = []
        for k in random.Random(SEED + j).sample(rej, min(10, len(rej))):
            r, g = st_rows[k], gens[k]
            props.append(dict(key=k, seed=r['seed'], reason=r['reason'], kind=P.get(k) or (EL.get(k) or {}).get('kind'),
                              first_error=(EL.get(k) or {}).get('first_error'), finish=g.get('finish'),
                              n_tokens=g.get('n_tokens'), parsed_statement=r.get('statement'), model_output=g['answer']))
        atts = []
        pf = PILOT / f'proofs.stage{j}.jsonl'
        if pf.exists():
            pr = rows(pf)
            PR = json.loads((out / f'proof.stage{j}.json').read_text())['per_key']
            for k in random.Random(SEED + 100 + j).sample(sorted(pr), min(10, len(pr))):
                atts.append(dict(key=k, reason=pr[k]['reason'], kind=PR[k]['kind'], first_error=PR[k].get('first_error'),
                                 finish=PR[k].get('finish'), n_tokens=PR[k].get('n_tokens'),
                                 statement=st_rows[k.rsplit('|', 1)[0]]['statement'], model_proof=pr[k]['proof']))
        res[f'stage{j}'] = dict(seed_proposals=SEED + j, seed_attempts=SEED + 100 + j, rejected_proposals=props,
                                failed_attempts=atts)
    Q.write_json(out / 'samples.json', res)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('part', choices=('parse', 'elab', 'proof', 'canary', 'pace', 'sample'))
    ap.add_argument('--stage', type=int)
    ap.add_argument('--out', default=str(Path.home() / 'd1s0' / 'forensics'))
    a = ap.parse_args()
    o = Path(a.out)
    o.mkdir(parents=True, exist_ok=True)
    f = globals()['part_' + a.part]
    f(o) if a.part in ('pace', 'sample') else f(a.stage, o)
    print('done', a.part, a.stage, flush=True)

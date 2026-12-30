#!/usr/bin/env python3
"""D1run: summary of the pilot forensics (reads forensics/*.json and the pilot's saved files; no Lean, no model).
The Lean error kinds are re-derived from the saved first errors with rules in a fixed order: forensics.ekind's 'parse error'
rule matched 'expected ' inside 'is expected to have type', so type mismatches were counted as parse errors there.
Usage: forensics_summary.py <forensics dir> <pilot dir> <out.json>"""
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

F, P, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
RULES = [('timeout', r'^timeout|deterministic timeout|maximum recursion|heartbeat'),
         ('environment or import error', r'object file|unknown package|unknown module|imports fail|could not resolve|file not found|no such file'),
         ('statement is not a proposition', r'is not a proposition'),
         ('type mismatch', r'type mismatch'),
         ('failed to synthesize instance', r'failed to synthesize'),
         ('stuck metavariables / cannot infer', r"don't know how to synthesize|is stuck|typeclass instance problem"),
         ('unknown identifier or constant', r'unknown (identifier|constant|namespace)'),
         ('invalid field / dot notation', r'invalid field|unknown field|invalid dotted|does not have a field|field notation'),
         ('function expected / too many arguments', r'function expected|too many (explicit )?arguments'),
         ('antiquotation ($x) in the statement', r'antiquot'),
         ('unsolved goals', r'unsolved goals'),
         ('syntax error', r'^(unexpected token|unexpected identifier|unterminated|missing end|invalid syntax|expected )'),
         ('tactic failed', r'failed|made no progress|did not|could not|no goals|linarith|omega|not applicable|motive is not type correct|dependent elimination')]

def kind(err):
    e = re.sub(r"^\{[^}]*\}\s*", '', err or '').strip()
    if not e:
        return None
    for name, rx in RULES:
        if re.search(rx, e, re.I | re.S):
            return name
    return 'other Lean error'

res = {}
for j in (3, 4, 5):
    pa = json.loads((F / f'parse.stage{j}.json').read_text())
    el = json.loads((F / f'elab.stage{j}.json').read_text())
    re_el = Counter()
    for k, v in el['per_key'].items():
        re_el[kind(v['first_error']) or v['kind']] += 1
    st = dict(snapshot=pa['snapshot'], proposals=pa['proposals'], sum_check=pa['sum_check'], seed_mismatch=pa['seed_mismatch'],
              parse_disagree=pa['parse_disagree'], losses_by_seed=pa['losses_by_seed'], losses_total=pa['losses_total'],
              no_single_theorem_kinds=pa['no_single_theorem_kinds'], seed_declaration_kinds=pa['seed_declaration_kinds'],
              finish=pa['finish_all'], answer_tokens_mean=pa['answer_tokens_mean'], prompt_tokens_mean=pa['prompt_tokens_mean'],
              elab_env_probe=[el['env_probe_before']['ok'], el['env_probe_after']['ok']], elab_rechecked=len(el['per_key']),
              elab_kinds_forensics=el['kinds'], elab_kinds_reclassified=dict(re_el.most_common()))
    seeded = sum(v for k, v in pa['no_single_theorem_kinds'].items() if 'seed declaration re-stated' in k)
    st['no_single_theorem_seed_restated'] = seeded
    pf = F / f'proof.stage{j}.json'
    if pf.exists():
        pr = json.loads(pf.read_text())
        re_pr = Counter()
        for k, v in pr['per_key'].items():
            kk = v['kind']
            if 'first_error' in v and kk not in ('passes on recheck', 'sorry'):
                kk = ('cut off at the token limit; ' if v.get('finish') == 'length' else '') + (kind(v['first_error']) or kk)
            re_pr[kk] += 1
        st.update(proof_attempts=pr['attempts'], proof_env_probe=[pr['env_probe_before']['ok'], pr['env_probe_after']['ok']],
                  proof_kinds_forensics=pr['kinds'], proof_kinds_reclassified=dict(re_pr.most_common()),
                  proof_passes_on_recheck=pr['kinds'].get('passes on recheck', 0))
    ca = json.loads((F / f'canary.stage{j}.json').read_text())
    real = ca['real_again']
    st['canary'] = dict(trivial=[(d, w) for k, d, w in ca['logged_filter'] if k == 'trivial'],
                        trivial_caught=sum(1 for k, d, w in ca['logged_filter'] if k == 'trivial' and w),
                        copy=[(d, w) for k, d, w in ca['logged_filter'] if k == 'copy'],
                        copy_caught=sum(1 for k, d, w in ca['logged_filter'] if k == 'copy' and w),
                        real_n=len(real), real_refused_in_run=sum(1 for r in real if r['in_run']),
                        real_refused_again=sum(1 for r in real if r['again']), real=real,
                        real_same_on_recheck=all(r['in_run'] == r['again'] for r in real),
                        dream=ca['logged_dream'], dream_caught=sum(1 for x in ca['logged_dream'] if x[2]))
    info = json.loads((P / f'stage{j}.info.json').read_text())
    st['stage_info'] = info
    res[f'stage{j}'] = st
res['report'] = json.loads((P / 'report.json').read_text())
OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False))
print(json.dumps({k: (v if k == 'report' else {kk: vv for kk, vv in v.items() if kk in ('losses_total', 'no_single_theorem_seed_restated', 'elab_kinds_reclassified', 'proof_kinds_reclassified', 'proof_passes_on_recheck', 'stage_info')} | {'canary': {kk: vv for kk, vv in v['canary'].items() if kk.endswith(('caught', '_n', 'again', 'run', 'recheck'))}}) for k, v in res.items()}, indent=1, ensure_ascii=False)[:9000])

#!/usr/bin/env python3
"""D1run review 1, finding 1 (U2): look for human proof text inside the prompts that were actually sent to the model.

Offline, CPU only, reads the committed prompt files (step0/prompts, pilot/prompts); nothing is changed or regenerated.
A hit is any Lean proof inside the user message other than 'by sorry': 'by' followed by code on the same or next line
(tactic; English prose after 'by' is listed apart as prose_not_counted), or a getElem proof argument "]'(...)" / "]'h" (term). Each hit is recorded with the section it sits in:
decls = "Relevant declarations (statements only)" (the view meant these to be statements only), file = the module-file
block above the formal statement, target = the "# Formal statement" block. Comments, docstrings and string literals are
removed first. The rule is broad on purpose (it also counts proofs inside def bodies), so it over-counts rather than
under-counts.

  python3 nsdt_fv/runs/D1run/scripts/prompt_proof_audit.py nsdt_fv/runs/D1run <out.json>      (from the repository root)
"""
import gzip
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

TACTIC = re.compile(r"\bby\b(?!\s*sorry\b)[ \t]*(?:\n[ \t]*)?([^\n]{1,80})")
TERM = re.compile(r"\]'(\([^\n]{1,80}|[A-Za-z_][\w.']*)")
DECLS, FSTMT = 'Relevant declarations (statements only):', '# Formal statement:'


def sections(text):
    a, b = text.find(DECLS), text.find(FSTMT)
    b = b if b >= 0 else len(text)
    f = text.find('```', a if a >= 0 else 0)
    out = []
    if a >= 0:
        out.append(('decls', text[a:f if 0 <= f < b else b]))
    if 0 <= f < b:
        out.append(('file', text[f:b]))
    out.append(('target', text[b:]))
    return out


# English after 'by' in literate text whose comment opener lies outside the shown part (lfrp chapters): not a proof.
PROSE = {'the', 'a', 'an', 'two', 'doing', 'assigning', 'substituting', 'implications', 'providing', 'walking', 'erasing',
         'extracting', 'combining', 'increments', 'adding', 'analyzing', 'following', 'using', 'repeated', 'proving', 'any',
         'this', 'that', 'its', 'their', 'one', 'some', 'definition', 'construction'}
STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"')


def code_only(body):
    """Lean comments (nested block comments, docstrings, line comments) and string literals removed: they hold English
    'by', not proofs. An unclosed block comment runs to the end of the section, as in Lean."""
    out, i, depth, n = [], 0, 0, len(body)
    while i < n:
        two = body[i:i + 2]
        if two == '/-':
            depth += 1; i += 2; continue
        if depth and two == '-/':
            depth -= 1; i += 2; out.append(' '); continue
        if depth:
            i += 1; continue
        if two == '--':
            j = body.find('\n', i); i = n if j < 0 else j; continue
        out.append(body[i]); i += 1
    return STRING.sub('""', ''.join(out))


def hits(text):
    res = []
    for sec, body in sections(text):
        body = code_only(body)
        for m in TACTIC.finditer(body):
            snip = m.group(1).strip()
            if not snip or snip.startswith('```'):
                continue                      # a bare trailing 'by' (the item's own ':= by', to be proved)
            w = re.match(r"[\w`]+", snip)
            prose = snip.startswith('`') or (w and w.group(0).lower() in PROSE)
            res.append((sec, 'prose' if prose else 'tactic', 'by ' + snip[:60]))
        for m in TERM.finditer(body):
            res.append((sec, 'term', "]'" + m.group(1)[:60]))
    return res


def main():
    run, outp = Path(sys.argv[1]), Path(sys.argv[2])
    out = dict(rule=__doc__.split('\n\n')[1], files={}, by_stage={})
    affected = defaultdict(set)
    stage_rec = defaultdict(Counter)
    snippets = defaultdict(Counter)
    prose = defaultdict(Counter)
    for part in ('step0', 'pilot'):
        for f in sorted((run / part / 'prompts').glob('*.jsonl.gz')):
            unit = f.name[:-len('.jsonl.gz')]
            stage = unit.split('.')[1]
            n = nh = ns = nsh = 0
            sec_c = Counter()
            for line in gzip.open(f, 'rt', encoding='utf-8'):
                r = json.loads(line)
                n += 1
                ns += r.get('n', 1)
                user = '\n'.join(m['content'] for m in r['messages'] if m['role'] == 'user')
                allh = set(hits(user))
                for sec, kind, snip in allh:
                    if kind == 'prose':
                        prose[f'{part}.{stage}'][f'{sec} | {snip}'] += 1
                h = {x for x in allh if x[1] != 'prose'}
                if not h:
                    continue
                nh += 1
                nsh += r.get('n', 1)
                for sec, kind, snip in h:
                    sec_c[sec] += 1
                    snippets[f'{part}.{stage}'][f'{sec} | {kind} | {snip}'] += 1
                if part == 'step0':
                    for sec, _, _ in h:
                        affected[sec].add((int(stage[5:]), r['id']))
                    affected['any'].add((int(stage[5:]), r['id']))
            # answer 4: samples = records x n (proposals or proof attempts generated from these prompts)
            out['files'][f'{part}/{unit}'] = dict(records=n, records_with_proof_text=nh, samples=ns,
                                                  samples_with_proof_text=nsh, by_section=dict(sec_c))
            stage_rec[f'{part}.{stage}']['records'] += n
            stage_rec[f'{part}.{stage}']['records_with_proof_text'] += nh
            stage_rec[f'{part}.{stage}']['samples'] += ns
            stage_rec[f'{part}.{stage}']['samples_with_proof_text'] += nsh
    for k in sorted(stage_rec):
        out['by_stage'][k] = dict(stage_rec[k], snippets=dict(snippets[k].most_common()),
                                  prose_not_counted=dict(prose[k].most_common()))
    out['affected_step0_items'] = {sec: sorted([j, i] for j, i in v) for sec, v in sorted(affected.items())}
    out['affected_step0_items_per_stage'] = {sec: dict(sorted(Counter(str(j) for j, _ in v).items()))
                                             for sec, v in sorted(affected.items())}
    outp.write_text(json.dumps(out, indent=1, ensure_ascii=False) + '\n')
    for k, v in out['by_stage'].items():
        print(k, v['records'], 'records,', v['records_with_proof_text'], 'with proof text,', len(v['snippets']), 'snippets')
    print('affected step 0 items per stage', out['affected_step0_items_per_stage'])


if __name__ == '__main__':
    main()

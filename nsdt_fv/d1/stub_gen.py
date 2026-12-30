"""D1: stand-in for c3/c3_gen.py in dry runs: same config file, same output files, no model and no GPU. It answers from
prompt text alone. Conjecture prompts get, by sample number: a trivial theorem, a duplicate of a theorem in the prompt, a
theorem about the seed, or no Lean block. Proof prompts get a wrong proof, then `by simp_all`, and so on. STUB_SLEEP adds
seconds per prompt (budget test). STUB_ANSWERS names a json file {"statements": [...], "proofs": [...]} whose entries are
used instead, in turn by sample number: known answers that take a dry run through the proof half."""
import gzip
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'c2'))
import c2_lib as L2  # noqa: E402


def answer(content, k, seed):
    fence = lambda s: f'<think>\n\n</think>\n\n```lean4\n{s}\n```'  # noqa: E731
    given = json.load(open(os.environ['STUB_ANSWERS'])) if os.environ.get('STUB_ANSWERS') else None
    m = re.search(r'# Declaration:\n```lean4\n(.*?)\n```', content, re.S)
    if m and given:
        return fence(given['statements'][k % len(given['statements'])])
    if m:
        name = re.search(r'\b(?:def|abbrev|structure|class|inductive|instance)\s+([^\s:({\[]+)', m.group(1))
        name = name.group(1) if name else 'Nat'
        h = int(hashlib.sha256(f'{content}{seed}{k}'.encode()).hexdigest(), 16) % 1000
        old = re.search(r'^theorem\s+\S+\s+[^\n]*:[^\n]*$', content, re.M)
        return [fence('theorem t (n : Nat) : n = n'),
                fence(old.group(0) if old else 'theorem t : True'),
                fence(f'theorem t (h : {h} < {h + 1}) : Nonempty (Stub {name} {h})'),
                'I could not think of one.'][k % 4]
    stmt = re.search(r'# Formal statement:\n```lean4\n(.*?) := by\n```', content, re.S).group(1)
    if given:
        return fence(f"{stmt} {given['proofs'][k % len(given['proofs'])]}")
    return fence(f'{stmt} := by\n  ' + ('exact wrong' if k % 2 == 0 else 'simp_all'))


def main():
    cfg = json.load(open(sys.argv[1]))
    out = Path(cfg['out_dir'])
    out.mkdir(parents=True, exist_ok=True)
    old = sorted(out.glob('chunk_*.jsonl.gz'))
    done = {json.loads(l)['id'] for f in old for l in gzip.open(f, 'rt')}
    recs = [r for r in map(json.loads, gzip.open(cfg['prompts'], 'rt')) if r['id'] not in done]
    for c in range(0, len(recs), cfg['chunk']):
        lines = []
        for r in recs[c:c + cfg['chunk']]:
            time.sleep(float(os.environ.get('STUB_SLEEP', 0)))
            for k in range(r.get('n', cfg['n'])):
                t = answer(r['messages'][-1]['content'], k, cfg['seed'])
                cand, why = L2.extract_candidate(t, {'thm_name': r['thm_name']})
                lines.append(json.dumps(dict(id=r['id'], k=k, n_tokens=len(t) // 4, prompt_tokens=0, finish='stop',
                                             cand=cand, extract=why, answer=t.split('</think>')[-1])))
        f = out / f'chunk_{len(old) + c // cfg["chunk"]:05d}.jsonl.gz'
        with gzip.open(f.with_suffix('.tmp'), 'wt') as g:
            g.write('\n'.join(lines) + '\n')
        os.replace(f.with_suffix('.tmp'), f)


if __name__ == '__main__':
    main()

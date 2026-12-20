"""C2 helpers (plan v0.1, Section 8.2, experiment C2): snapshot indexes, curated and retrieved context, prompts
(Appendix D wrapped in each base model's chat format), proof extraction from model outputs, and metrics.

Ported from Ben Goertzel's C2_colab_v2.ipynb (cell c2_lib.py) to the JupyterHub pod and the C1 stream of task
t-2026-12-19-nsdt-fv-c1 (~/c1/stream/obligations.jsonl). Changes from the notebook, all marked "pod port":
- obligations use C1's field names (file, prefix_len, src_up_to_decl, deps_project, snapshot_id); the file so far is
  C1's src_up_to_decl (for wake obligations it is already redacted under rule L1 by C1's materializer: span and text
  redaction of every held-out proof), so the notebook's redact_held_out is not needed;
- project_modules and has_sorry come from the notebook's c1_lib cell (copied below);
- helper declarations taken from a model's answer are limited to theorem/lemma/def/abbrev without instance,
  implemented_by or extern attributes (the notebook took any declaration kind but 'example'), so a helper cannot change
  how the given statement elaborates.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
from collections import defaultdict
from pathlib import Path

from collections import Counter

import c2_extract as X

CTX_KINDS_FULL = ('def', 'abbrev', 'structure', 'class', 'inductive', 'coinductive', 'instance', 'opaque', 'axiom',
                  'irreducible_def')
SYSTEM = 'You are an expert in mathematics and proving theorems in Lean 4.'
INSTRUCTION = 'Think about and solve the following problem step by step in Lean 4.'


def project_modules(repo_dir):
    """(module -> source path) for the project's own modules: built .olean files under .lake/build/lib(/lean),
    matched to source files; plus source modules under the same roots that have no .olean yet.
    (Copied from the notebook's c1_lib cell.)"""
    repo_dir = Path(repo_dir)
    libs = [repo_dir / '.lake' / 'build' / 'lib' / 'lean', repo_dir / '.lake' / 'build' / 'lib']
    lib = next((l for l in libs if l.exists() and any(l.rglob('*.olean'))), None)
    built = set()
    if lib:
        built = {str(p.relative_to(lib).with_suffix('')).replace('/', '.') for p in lib.rglob('*.olean')}
    srcs = {}
    for p in repo_dir.rglob('*.lean'):
        rel = p.relative_to(repo_dir)
        if any(part in ('.lake', 'lake-packages', '.git') for part in rel.parts):
            continue
        srcs[str(rel)] = p
    roots = Counter()
    mod2src = {}
    for rel in srcs:
        stem = rel[:-5]
        for cut in range(0, stem.count('/') + 1):
            parts = stem.split('/')
            mod = '.'.join(parts[cut:])
            if mod in built:
                mod2src[mod] = rel
                roots['/'.join(parts[:cut])] += 1
                break
    unbuilt = {}
    for rel in srcs:
        if rel in mod2src.values() or Path(rel).name.lower() in ('lakefile.lean',):
            continue
        for root in roots:
            if root == '' or rel.startswith(root + '/'):
                mod = rel[len(root) + 1 if root else 0:-5].replace('/', '.')
                unbuilt[mod] = rel
                break
    return mod2src, unbuilt


def has_sorry(proof):
    """sorry or admit outside comments (copied from the notebook's c1_lib cell)."""
    return re.search(r'(?<![\w.])(sorry|admit)(?![\w])', X.strip_comments(proof or '')) is not None


def decl_full_text(d):
    return (d['thm_stmt'] + (d.get('stmt_proof_sep') or ' ') + d['ground_truth_proof']).strip() if d['ground_truth_proof'] \
        else d['thm_stmt'].strip()


def decl_key(d):
    return (d['rel_path'], d['name'], X.stmt_hash(d))


class SnapIndex:
    """Declarations of one snapshot, the project's import graph, and what is in scope at a given declaration."""

    def __init__(self, repo_dir):
        self.repo_dir = Path(repo_dir)
        files, decls = X.parse_tree(self.repo_dir)
        self.decls = [d for d in decls if d['name']]
        self.files = files
        mod2src, unbuilt = project_modules(self.repo_dir)
        self.mod2src = dict(unbuilt)          # pod port: unbuilt source modules count for scope too
        self.mod2src.update(mod2src)
        # files without a built module still get a module name from their path (for scope only)
        self.src2mod = {v: k for k, v in self.mod2src.items()}
        self.by_name = defaultdict(list)
        self.by_file = defaultdict(list)
        for i, d in enumerate(self.decls):
            self.by_name[d['name']].append(i)
            self.by_file[d['rel_path']].append(i)
        self.imports = {}
        for rel, info in files.items():
            mods = []
            for line in info['imports']:
                for m in line.split()[1:]:
                    if m in self.mod2src:
                        mods.append(m)
            self.imports[rel] = mods
        self._closure = {}
        self._text = {}

    def text(self, rel):
        if rel not in self._text:
            self._text[rel] = (self.repo_dir / rel).read_text(encoding='utf-8')
        return self._text[rel]

    def import_closure(self, rel):
        """Project source files transitively imported by `rel`."""
        if rel in self._closure:
            return self._closure[rel]
        seen, todo = set(), [self.mod2src[m] for m in self.imports.get(rel, []) if m in self.mod2src]
        while todo:
            f = todo.pop()
            if f in seen:
                continue
            seen.add(f)
            todo.extend(self.mod2src[m] for m in self.imports.get(f, []) if m in self.mod2src)
        self._closure[rel] = seen
        return seen

    def available(self, ob):
        """Indices of declarations in scope at the obligation: earlier in the same file, or in an imported file."""
        files = self.import_closure(ob['file'])               # pod port: C1 field names
        out = [i for f in files for i in self.by_file.get(f, [])]
        out += [i for i in self.by_file.get(ob['file'], []) if self.decls[i]['start'] < ob['prefix_len']]
        return out

    def resolve(self, name):
        """A dependency name to declaration indices; constructors and fields resolve to their parent type."""
        parts = name.split('.')
        for k in range(len(parts), max(0, len(parts) - 3), -1):
            n = '.'.join(parts[:k])
            if n in self.by_name:
                return self.by_name[n]
        return []


def ctx_entry(d, per_decl_chars=1200):
    t = decl_full_text(d) if d['kind'] in CTX_KINDS_FULL else d['thm_stmt'].strip()
    return t if len(t) <= per_decl_chars else t[:per_decl_chars] + '\n  -- (truncated)'


def render_context(idx, indices, max_decls=30, max_chars=6000, held_stmt=None, held_proofs=None):
    """Definitions first, then lemmas, each in source order; within the budgets.
    Pod port (rule L1, training prompts only): a declaration that is a held-out obligation (test or benchmark, any
    window; held_stmt: name -> C1's statement) is shown by C1's statement, never by the parser's text (instances proved
    with 'where' were shown in full); an entry whose text still contains a held-out proof (held_proofs: normalized
    proof texts) is dropped."""
    ds = sorted({i for i in indices}, key=lambda i: (idx.decls[i]['kind'] == 'theorem', idx.decls[i]['rel_path'],
                                                     idx.decls[i]['start']))
    out, used, seen = [], 0, set()
    for i in ds:
        if len(out) >= max_decls:
            break
        e = ctx_entry(idx.decls[i])
        if held_stmt is not None and idx.decls[i]['name'] in held_stmt:
            e = held_stmt[idx.decls[i]['name']].strip()
            e = e if len(e) <= 1200 else e[:1200] + '\n  -- (truncated)'
        if held_proofs and any(p in X.norm_ws(e) for p in held_proofs):
            continue
        if (idx.decls[i]['name'], e) in seen:          # the same declaration reached through several names
            continue
        seen.add((idx.decls[i]['name'], e))
        if used + len(e) > max_chars:
            continue
        out.append(e)
        used += len(e) + 2
    return '\n\n'.join(out)


def curated_indices(idx, ob):
    """The declarations the ground-truth proof and statement use (C1's Lean dependency pass), in scope."""
    avail = set(idx.available(ob))
    own = set(idx.by_name.get(ob['thm_name'], []))
    out = []
    for n in ob.get('deps_project') or []:
        for i in idx.resolve(n):
            if i in avail and i not in own:
                out.append(i)
    return out


_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_']*|[^\sA-Za-z0-9_]")


def lex_tokens(s):
    toks = []
    for t in _TOKEN_RE.findall(s):
        toks.append(t.lower())
        parts = re.split(r'[._]|(?<=[a-z])(?=[A-Z])', t)
        if len(parts) > 1:
            toks.extend(p.lower() for p in parts if p)
    return toks


class Retriever:
    """Lexical (BM25) and embedding retrieval over a snapshot's declarations, fused by reciprocal rank."""

    def __init__(self, idx, emb=None):
        from rank_bm25 import BM25Okapi
        self.idx = idx
        self.docs = [d['name'] + ' ' + ctx_entry(d, 600) for d in idx.decls]
        self.bm25 = BM25Okapi([lex_tokens(t) for t in self.docs]) if self.docs else None
        self.emb = emb            # (numpy array of normalized doc embeddings, function query -> normalized vector)

    def indices(self, ob, k=30, query_vec=None):
        import numpy as np
        avail = [i for i in self.idx.available(ob) if self.idx.decls[i]['name'] != ob['thm_name']]
        if not avail or self.bm25 is None:
            return []
        q = ob['thm_stmt']
        lex = self.bm25.get_scores(lex_tokens(q))
        ranks = defaultdict(float)
        order = sorted(avail, key=lambda i: -lex[i])
        for r, i in enumerate(order):
            ranks[i] += 1.0 / (60 + r)
        if self.emb is not None and query_vec is not None:
            sims = self.emb[avail] @ query_vec
            order = [avail[j] for j in np.argsort(-sims)]
            for r, i in enumerate(order):
                ranks[i] += 1.0 / (60 + r)
        return sorted(ranks, key=lambda i: -ranks[i])[:k]


def redact_held_out(idx, rel, upto, held_out_keys):
    """The file text before `upto`, with the proofs of held-out declarations (test and benchmark obligations of any
    window) replaced by `sorry` (rule L1: their proofs never reach training)."""
    text = idx.text(rel)
    spans = []
    for i in idx.by_file.get(rel, []):
        d = idx.decls[i]
        if d['start'] < upto and d['kind'] == 'theorem' and decl_key(d) in held_out_keys:
            spans.append((d['start'] + len(d['thm_stmt']), min(d['end'], upto)))
    out, pos = [], 0
    for a, b in sorted(spans):
        if a < pos:
            continue
        out.append(text[pos:a])
        out.append(' := by\n  sorry')
        pos = b
    out.append(text[pos:upto])
    return ''.join(out)


def file_so_far(prefix, max_chars=6000):
    """Import header plus the end of the file before the declaration."""
    if len(prefix) <= max_chars:
        return prefix
    lines = prefix.split('\n')
    header = []
    for l in lines:
        if l.startswith('import ') or not l.strip():
            header.append(l)
        else:
            break
    head = '\n'.join(header).strip()
    tail = prefix[-(max_chars - len(head) - 20):]
    tail = tail[tail.find('\n') + 1:] if '\n' in tail else tail
    return head + '\n\n-- ...\n\n' + tail


def build_user_prompt(ob, context, fsf):
    module = ob.get('module') or ob['file']
    problem = (f"Repository: {ob['repo']}   Module: {module}\n"
               f"Relevant declarations (statements only):\n{context or '(none)'}\n\n"
               f"File so far:\n```lean4\n{fsf}\n```\n"
               'Prove the formal statement below. The declarations and the file above are in scope.')
    formal = ob['thm_stmt'].rstrip() + ' := by'
    return INSTRUCTION + f"\n# Problem:\n{problem}" + f"\n# Formal statement:\n```lean4\n{formal}\n```\n"


def messages(user):
    return [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}]


def sft_target(ob):
    """Training target for B6: an empty reasoning block, then the human proof in a Lean block."""
    pf = ob['ground_truth_proof'].strip()
    body = ob['thm_stmt'].rstrip() + (' ' if pf.startswith(':=') else '\n') + pf      # pod port: no stmt_proof_sep in C1
    return '<think>\n\n</think>\n\n```lean4\n' + body + '\n```'


# ------------------------------------------------------------------ extraction
_BLOCK_RE = re.compile(r"```[ \t]*(?:lean4|lean|Lean4|Lean)?[ \t]*\n(.*?)```", re.S)
AUX_KINDS = ('theorem', 'def', 'abbrev')
_BAD_ATTR = re.compile(r'instance|implemented_by|extern|macro|elab')
_SCOPE_LINE = re.compile(r'^\s*(import|namespace|section|end|open|set_option|universe|variable)\b')


def extract_candidate(text, ob):
    """(candidate or None, reason). A candidate is the proof of the target theorem from the model's last Lean block,
    plus any helper declarations written before it. The statement is never taken from the model."""
    if '<think>' in text and '</think>' not in text:
        return None, 'reasoning not finished'
    answer = text.split('</think>')[-1]
    blocks = _BLOCK_RE.findall(answer)
    if not blocks:
        tail = answer.rsplit('```lean4', 1)
        if len(tail) == 2:
            blocks = [tail[1]]          # an unclosed final block (output hit the token limit)
        else:
            return None, 'no Lean block'
    code = blocks[-1]
    try:
        _, decls = X.parse_file(code)
    except Exception:
        decls = []
    target = ob['thm_name'].split('.')[-1]
    ths = [d for d in decls if d['kind'] == 'theorem']
    cand = [d for d in ths if d['local_name'].split('.')[-1] == target] or ths[-1:]
    if not cand:
        s = code.strip()
        if s.startswith(('by', ':=')):
            if has_sorry(s):                         # pod port: the notebook did not test this path for sorry
                return None, 'sorry or axiom'
            return {'proof': s if s.startswith(':=') else ':= ' + s, 'aux': ''}, 'proof only'
        return None, 'no theorem in block'
    d = cand[-1]
    proof = d['ground_truth_proof'].strip()
    if not proof:
        return None, 'empty proof'
    helpers = [x for x in decls if x['start'] < d['start'] and x['kind'] != 'example']
    # pod port: helpers are lemmas and plain definitions only, so they cannot change how the statement elaborates
    if any(x['kind'] not in AUX_KINDS or _BAD_ATTR.search(x.get('attrs') or '') for x in helpers):
        return None, 'helper kind not allowed'
    aux = '\n\n'.join(decl_full_text(x) for x in helpers)
    aux = '\n'.join(l for l in aux.split('\n') if not _SCOPE_LINE.match(l))
    if has_sorry(proof) or has_sorry(aux) or re.search(r'(?m)^\s*axiom\b', aux):
        return None, 'sorry or axiom'
    return {'proof': proof, 'aux': aux}, 'ok'


def cand_hash(c):
    return hashlib.sha1((c['aux'] + '\x00' + c['proof']).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ metrics
def pass_at_k(results):
    """results: {ob_id: [bool per candidate]} -> {ob_id: solved}"""
    return {k: any(v) for k, v in results.items()}


def stage_average(solved, obs_by_stage):
    rates = []
    for s, ids in sorted(obs_by_stage.items()):
        ids = [i for i in ids if i in solved]
        if ids:
            rates.append(sum(solved[i] for i in ids) / len(ids))
    return sum(rates) / len(rates) if rates else None


def pooled(solved, ids):
    ids = [i for i in ids if i in solved]
    return sum(solved[i] for i in ids) / len(ids) if ids else None


def paired_bootstrap(a, b, obs_by_stage, n=10000, seed=0, stage_avg=True):
    """Stage-stratified paired bootstrap of (a - b) for two solved maps; returns (point, lo, hi)."""
    rng = random.Random(seed)
    stages = {s: [i for i in ids if i in a and i in b] for s, ids in obs_by_stage.items()}
    stages = {s: v for s, v in stages.items() if v}

    def stat(sample):
        if stage_avg:
            r = [sum(a[i] - b[i] for i in v) / len(v) for v in sample.values()]
            return sum(r) / len(r)
        allv = [a[i] - b[i] for v in sample.values() for i in v]
        return sum(allv) / len(allv)
    point = stat(stages)
    vals = sorted(stat({s: [rng.choice(v) for _ in v] for s, v in stages.items()}) for _ in range(n))
    return point, vals[int(0.025 * n)], vals[int(0.975 * n) - 1]
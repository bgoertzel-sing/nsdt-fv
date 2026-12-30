"""D1: leakage checks L-a to L-e (design section 2). `texts` is build_view()['texts'].

Run-level checks raise Leak (the run is refused); dream-level checks return a reason or None (the dream is dropped).
"""
import re

from .view import HELD, MIN_PROOF, X, citations, signature  # view sets sys.path
from nsdt_fv.data.extract import statement_core

NGRAM, NEAR = 5, 0.8
TOK = re.compile(r"[^\W\d][\w'.]*|\d+|[^\s\w]")


class Leak(RuntimeError):
    pass


def norm(s):
    return ' '.join(s.split())


def squash(s):
    return ''.join(s.split())


def held(texts):
    return {i: t for i, t in texts.items() if t['split'] in HELD}


def check_no_stage_proof(items, texts):
    """L-a. items: {label: text}, every prompt."""
    proofs = [(t['decl'], squash(t['proof'])) for t in texts.values() if len(norm(t['proof'])) >= MIN_PROOF]
    hits = [(k, d) for k, s in items.items() for q in [squash(s)] for d, p in proofs if p in q]
    if hits:
        raise Leak(f'L-a: {len(hits)} stage proofs in prompts, first {hits[:3]}')


def test_mentions(items, texts, kept_names=frozenset()):
    """L-b hits: [(label, decl, 'name' | 'statement')]. Names are resolved through the namespaces and opens of the text
    (view.citations); a statement counts when a declaration in the text has the same binders and type, or when its
    text (40+ characters without whitespace) occurs anywhere."""
    h = held(texts)
    names = {t['decl'].split('~')[0] for t in h.values()}
    sigs = {signature(t['statement']): t['decl'] for t in h.values()}
    out = []
    for k, s in items.items():
        out += [(k, d, 'name') for _, _, d in citations(s, names, set(kept_names) - names)]
        q = squash(s)
        out += [(k, d, 'statement') for g, d in sigs.items() if len(g) >= MIN_PROOF and g in q]
        out += [(k, sigs[g], 'statement') for d in X.parse_file(s)[1] if d['kind'] == 'theorem'
                for g in [signature(d['thm_stmt'])] if g in sigs and len(g) < MIN_PROOF]
    return out


def check_no_test_statement(items, texts, kept_names=frozenset()):
    """L-b. items: every dream prompt, retrieval document and training text."""
    hits = test_mentions(items, texts, kept_names)
    if hits:
        raise Leak(f'L-b: {len(hits)} mentions of test theorems, first {hits[:3]}')


def grams(stmt):
    t = TOK.findall(signature_spaced(stmt))
    return {tuple(t[i:i + NGRAM]) for i in range(len(t) - NGRAM + 1)} or {tuple(t)}


def signature_spaced(stmt):
    core = re.sub(r'\s*:=\s*(by)?\s*$', '', statement_core(stmt).rstrip())
    return re.sub(r'^\s*(theorem|lemma|instance|example|def|abbrev)\b\s*(?:[^\s:({\[⦃]+)?', '', core)


def overlap(a, b):
    """Jaccard overlap of the token 5-gram sets."""
    a, b = grams(a), grams(b)
    return len(a & b) / len(a | b)


def restates(dream_stmt, texts, prove=None):
    """L-c. prove(goal_stmt, from_stmt) -> bool runs Lean with exact / simpa using / symm; None = text match only."""
    s = signature(dream_stmt)
    for i, t in held(texts).items():
        if signature(t['statement']) == s:
            return f'L-c equal {t["decl"]}'
    if prove:
        for i, t in held(texts).items():
            if prove(dream_stmt, t['statement']) or prove(t['statement'], dream_stmt):
                return f'L-c restates {t["decl"]}'
    return None


def near_copy(dream_stmt, texts):
    """L-d."""
    for t in held(texts).values():
        if overlap(dream_stmt, t['statement']) >= NEAR:
            return f'L-d near {t["decl"]}'
    return None


def uses_test(constants, texts):
    """L-e. constants: names in the kernel proof term."""
    bad = {t['decl'].split('~')[0] for t in held(texts).values()} & set(constants)
    return f'L-e uses {sorted(bad)[0]}' if bad else None

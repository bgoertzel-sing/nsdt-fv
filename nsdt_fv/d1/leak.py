"""D1: leakage checks L-a to L-e (design section 2). `texts` is build_view()['texts'].

Run-level checks raise Leak (the run is refused); dream-level checks return a reason or None (the dream is dropped).
"""
import re

from .view import HELD, MIN_PROOF, X, citations, signature  # view sets sys.path
from .view import module_files as X_modules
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


def _to_unmatched_close(s):
    """s up to the first closing bracket it didn't open: `norm_num) : Nat := ...` -> `norm_num`."""
    depth = 0
    for i, c in enumerate(s):
        depth += (c in '([{⟨⦃') - (c in ')]}⟩⦄')
        if depth < 0:
            return s[:i]
    return s


def embedded_proofs(snap_dir):
    """L-a, second source: {probe: 'file:line'} for every `by` block of the RAW snapshot, whatever declaration it is in. Read
    line by line here, without the view's code, so an error in the view's cuts can't hide itself. A probe is the first 40
    non-blank characters of a block (so a truncated entry still matches), with and without comments."""
    out = {}
    for rel in sorted({str(r) for r in X_modules(snap_dir).values()}):
        raw = (snap_dir / rel).read_text(encoding='utf-8', errors='replace')
        for text in (raw, X.strip_comments(raw)):
            lines, code = text.split('\n'), X.strip_comments(raw).split('\n')
            for k, l in enumerate(code):
                for m in re.finditer(r"(?<![\w.'])(?:decreasing_)?by(?![\w'])", l):
                    body = [lines[k][m.end():]]
                    base = None if not l[m.end():].strip() else len(l) - len(l.lstrip()) + 1
                    last = k
                    for q in range(k + 1, len(lines)):
                        if code[q].strip():
                            ind = len(code[q]) - len(code[q].lstrip())
                            base = max(ind, 1) if base is None else base
                            if ind < base:
                                break
                            last = q
                        body.append(lines[q])
                    # a block that is only `sorry` holds no proof, and a comment after the block isn't part of it
                    only = [l[m.end():]] + code[k + 1:last + 1]
                    if squash(_to_unmatched_close('\n'.join(only))) == 'sorry':
                        continue
                    p = squash(_to_unmatched_close('\n'.join(body[:last - k + 1])))
                    if len(p) >= MIN_PROOF:
                        out.setdefault(p[:MIN_PROOF], f'{rel}:{k + 1}')
    return out


def check_no_stage_proof(items, texts, embedded):
    """L-a. items: {label: text}, every prompt. embedded: embedded_proofs(snapshot dir), required so it can't be forgotten."""
    proofs = [(t['decl'], squash(t['proof'])) for t in texts.values() if len(norm(t['proof'])) >= MIN_PROOF]
    hits = []
    for k, s in items.items():
        q, c = squash(s), squash(X.strip_comments(s))
        # third form: a proof commented out with `--` on each line
        u = squash('\n'.join(l.lstrip().lstrip('-') if l.lstrip().startswith('--') else l for l in s.split('\n')))
        hits += [(k, d) for d, p in proofs if p in q or p in u]
        hits += [(k, w) for p, w in embedded.items() if p in q or p in c or p in u]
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

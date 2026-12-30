"""D1: prompts. Everything shown to a model comes from the redacted view; `guard` is run on the final messages, so a
leak through any route (file prefix, lookup, seed) refuses the run."""
import random
import re

from . import leak as K
from .view import HELD, X  # view sets sys.path
import c2_lib as L2  # noqa: E402

CONJECTURE = 'Propose one new theorem in Lean 4 about the declaration below.'
SEED_KINDS = ('def', 'abbrev', 'structure', 'class', 'inductive', 'instance')


def proof_prompt(repo, module, statement, context, file_text):
    """C2's prompt text, so the format is the one the adapters know."""
    ob = dict(repo=repo, module=module, file=module, thm_stmt=statement)
    return L2.messages(L2.build_user_prompt(ob, context, L2.file_so_far(file_text)))


def conjecture_prompt(repo, module, seed_text, context, file_text):
    return L2.messages(
        f'{CONJECTURE}\n# Problem:\nRepository: {repo}   Module: {module}\n'
        f'Relevant declarations (statements only):\n{context or "(none)"}\n\n'
        f'File so far:\n```lean4\n{L2.file_so_far(file_text)}\n```\n'
        'The declarations and the file above are in scope. State a true, non-trivial theorem that uses the declaration '
        f'below and is not already stated above. Give the statement only, without a proof.\n'
        f'# Declaration:\n```lean4\n{seed_text}\n```\n')


def new_seeds(lookup, previous_names):
    """Declarations of the view that the project's previous snapshot didn't have (previous_names: qualified names)."""
    return [i for i, d in enumerate(lookup.decls)
            if d['kind'] in SEED_KINDS and d['name'] and d['name'] not in previous_names]


def draw_seeds(lookup, candidates, n, seed):
    """n seeds, evenly over modules: modules in a random cycle, each going through its own shuffled seeds."""
    rng, by = random.Random(seed), {}
    for i in candidates:
        by.setdefault(lookup.decls[i]['rel'], []).append(i)
    if not by:
        raise ValueError('no new definitions or instances in this stage')
    mods = sorted(by)
    rng.shuffle(mods)
    for m in mods:
        rng.shuffle(by[m])
    return [by[m][(k // len(mods)) % len(by[m])] for k in range(n) for m in [mods[k % len(mods)]]]


def text_of(messages):
    return '\n'.join(m['content'] for m in messages)


CTX = ('Relevant declarations (statements only):\n', '\n\nFile so far:\n')


FIELD = re.compile(r"^[ \t]+((?:[^\W\d][\w']*[ \t]+)*[^\W\d][\w']*)[ \t]*(?:[({\[][^\n]*)?:(?!=)", re.M)


# a comment with no other comment opening inside it, so an unclosed one can't swallow code
COMMENT = re.compile(r'/-(?:(?!/-|-/).)*-/|--[^\n]*', re.S)


def _labels_out(e, short):
    """Field labels of a structure value, blanked: `name args :=` at the start of an indented line, and the shorthand item
    `name` directly inside `{ x with .., name, .. }`. A name used as a value, an argument or in a tuple stays."""
    alt = '(?:' + '|'.join(map(re.escape, sorted(short))) + ')'
    e = re.sub(r"^([ \t]+)" + alt + r"(?=(?:[ \t]+[\w']+)*[ \t]*:=)", r'\1lookup_field', e, flags=re.M)

    def brace(m):
        b = m.group(0)

        def item(x):
            before = b[:x.start()]
            return x.group(0) if before.count('(') != before.count(')') else x.group(1) + 'lookup_field'
        return re.sub(r"(,\s*)" + alt + r"(?=\s*[,}])", item, b)
    return re.sub(r"\{[^{}⟨⟩\[\]]*\bwith\b[^{}⟨⟩\[\]]*\}", brace, e)


def own_names_out(text, texts):
    """The lookup shows declarations without their namespace, so another module's `theorem soundness` would be read as the
    removed `soundness` of the file's namespace. The name a lookup entry declares is blanked before the name search, unless
    the entry states what a test theorem states or the name is written out as a test theorem's full name. In a structure or
    class entry its field names are blanked too, comments included: there they mean the field. In other
    entries only field labels are blanked (`_labels_out`). (Real uses of a removed
    theorem were already replaced in the view, with the right namespace.) In comments of the
    lookup part a bare word such as `soundness` is prose; a dotted name there still counts, and so do a name after
    `theorem` or `lemma` and a test theorem that has no namespace. All other names, and everything outside the lookup part, are searched as they are. This text is for
    the name search only; statements are searched in the unchanged prompt."""
    a = text.find(CTX[0])
    b = text.find(CTX[1], a)
    if a < 0 or b < 0:
        return text
    a += len(CTX[0])
    ctx = text[a:b]
    held = [t for t in texts.values() if t['split'] in HELD]
    sigs, names = {K.signature(t['statement']) for t in held}, {t['decl'].split('~')[0] for t in held}
    prose = {n.split('.')[-1] for n in names if '.' in n} - names
    for d in reversed(X.parse_file(ctx)[1]):
        if d['kind'] in ('structure', 'class'):
            e = ctx[d['start']:d['end']]
            fields = {n for f in FIELD.finditer(X.strip_comments(e)) for n in f.group(1).split()}
            if fields:
                e = re.sub(r"(?<![\w.'])(?:" + '|'.join(map(re.escape, sorted(fields))) + r")(?![\w'])", 'lookup_field', e)
                ctx = ctx[:d['start']] + e + ctx[d['end']:]
        elif prose:
            ctx = ctx[:d['start']] + _labels_out(ctx[d['start']:d['end']], prose) + ctx[d['end']:]
        m = re.compile(r"\b(?:theorem|lemma|def|abbrev|instance|structure|class|inductive)\s+([^\s:({\[⦃]+)").search(
            ctx, d['start'])
        if m and m.group(1) not in names and K.signature(d['thm_stmt']) not in sigs:
            ctx = ctx[:m.start(1)] + 'lookup_entry' + ctx[m.end(1):]
    if prose:
        word = re.compile(r"(?<![\w'.])(?:" + '|'.join(map(re.escape, sorted(prose))) + r")(?![\w'.]*[\w'])")

        def blank(m):
            c = m.group(0)
            return word.sub(lambda w: w.group(0) if re.search(r'\b(?:theorem|lemma|instance)\s+$', c[:w.start()]) else 'word', c)
        ctx = COMMENT.sub(blank, ctx)
    return text[:a] + ctx + text[b:]


def with_parts(i, text):
    """The prompt and, separately, its lookup part and each code block: read as one text, a declaration at the end of a part
    would run on into the prose after it and a short test statement there would not be recognised."""
    out = {i: text}
    a = text.find(CTX[0])
    b = text.find(CTX[1], a)
    if 0 <= a < b:
        out[f'{i} [lookup]'] = text[a + len(CTX[0]):b]
    for k, m in enumerate(re.finditer(r'```lean4\n(.*?)\n```', text, re.S)):
        out[f'{i} [block {k}]'] = m.group(1)
    return out


def guard(prompts, texts, kept_names, embedded, scoring=None):
    """prompts: {id: messages}. L-a on all; L-b on dream prompts. scoring: {id: (decl, statement)} for prompts that must
    show their own target: the target is taken out before the L-b search, every other test theorem still counts."""
    flat = {i: text_of(m) for i, m in prompts.items()}
    K.check_no_stage_proof(flat, texts, embedded)
    hits = []
    for i, s in flat.items():
        t = texts
        if scoring is not None:
            decl, stmt = scoring[i]
            t = {k: x for k, x in texts.items() if x['split'] in HELD and x['decl'] != decl
                 and K.signature(x['statement']) != K.signature(stmt)}
        for kind, text in (('statement', s), ('name', own_names_out(s, texts))):
            if scoring is not None:
                text = text.replace(scoring[i][1].rstrip(), '')
            hits += [h for h in K.test_mentions(with_parts(i, text), t, kept_names) if h[2] == kind]
    if hits:
        raise K.Leak(f'L-b: {len(hits)} mentions of test theorems, first {hits[:3]}')

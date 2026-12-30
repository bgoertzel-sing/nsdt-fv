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


def own_names_out(text, texts):
    """The lookup shows declarations without their namespace, so another module's `theorem soundness` would be read as the
    removed `soundness` of the file's namespace. The name a lookup entry declares is blanked before the name search, unless
    the entry states what a test theorem states or the name is written out as a test theorem's full name. In a structure or
    class entry its field names are blanked too, comments included: there they mean the field. (Real uses of a removed
    theorem were already replaced in the view, with the right namespace.) All other names, and everything outside the
    lookup part, are searched as they are."""
    a = text.find(CTX[0])
    b = text.find(CTX[1], a)
    if a < 0 or b < 0:
        return text
    a += len(CTX[0])
    ctx = text[a:b]
    held = [t for t in texts.values() if t['split'] in HELD]
    sigs, names = {K.signature(t['statement']) for t in held}, {t['decl'].split('~')[0] for t in held}
    for d in reversed(X.parse_file(ctx)[1]):
        if d['kind'] in ('structure', 'class'):
            e = ctx[d['start']:d['end']]
            fields = {n for f in FIELD.finditer(X.strip_comments(e)) for n in f.group(1).split()}
            if fields:
                e = re.sub(r"(?<![\w.'])(?:" + '|'.join(map(re.escape, sorted(fields))) + r")(?![\w'])", 'lookup_field', e)
                ctx = ctx[:d['start']] + e + ctx[d['end']:]
        m = re.compile(r"\b(?:theorem|lemma|def|abbrev|instance|structure|class|inductive)\s+([^\s:({\[⦃]+)").search(
            ctx, d['start'])
        if m and m.group(1) not in names and K.signature(d['thm_stmt']) not in sigs:
            ctx = ctx[:m.start(1)] + 'lookup_entry' + ctx[m.end(1):]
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


def guard(prompts, texts, kept_names, scoring=None):
    """prompts: {id: messages}. L-a on all; L-b on dream prompts. scoring: {id: (decl, statement)} for prompts that must
    show their own target: the target is taken out before the L-b search, every other test theorem still counts."""
    flat = {i: text_of(m) for i, m in prompts.items()}
    K.check_no_stage_proof(flat, texts)
    flat = {i: own_names_out(s, texts) for i, s in flat.items()}
    if scoring is None:
        K.check_no_test_statement({k: s for i, t in flat.items() for k, s in with_parts(i, t).items()}, texts, kept_names)
        return
    for i, s in flat.items():
        decl, stmt = scoring[i]
        others = {k: t for k, t in texts.items() if t['split'] in HELD and t['decl'] != decl
                  and K.signature(t['statement']) != K.signature(stmt)}
        K.check_no_test_statement(with_parts(i, s.replace(stmt.rstrip(), '')), others, kept_names)

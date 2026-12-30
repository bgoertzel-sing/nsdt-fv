"""D1: the canaries (design L-f and section 6). Plants are cut from the RAW snapshot source by the recorded hashes, not from
the view or its records, and are chosen by seed, not by hand. Any miss raises CanaryMiss: the run is refused."""
import random
import re

from . import filters as F
from . import leak as K
from .view import HELD, X, locate, module_files, signature


class CanaryMiss(RuntimeError):
    pass


def raw_theorems(snap_dir, snapshot_id, manifest):
    """{id: (decl, split, statement, proof, rel, start)} read from the raw source."""
    mf, by = {k: str(v) for k, v in module_files(snap_dir).items()}, {}
    for r in manifest:
        if r['snapshot_id'] == snapshot_id and r['module'] in mf:
            by.setdefault(mf[r['module']], []).append(r)
    out = {}
    for rel, rows in by.items():
        text, want = (snap_dir / rel).read_text(encoding='utf-8', errors='replace'), {}
        for r in rows:
            want.setdefault(r['statement_sha256'], []).append(r)
        for i, (s, b, e) in locate(text, want).items():
            r = next(x for x in rows if x['id'] == i)
            out[i] = (r['decl'].split('~')[0], r['split'], text[s:b], text[b:e], rel, s)
    return out


def as_dream(stmt):
    return F.parse_statement(re.sub(r'^\s*(?:lemma|instance)\b', 'theorem', F.statement_core(stmt)))


def rename(stmt):
    """Every explicitly bound variable gets a fresh name."""
    sig = stmt.split(F.NAME, 1)[1]
    names = {n for _, ns, _ in F.binders(sig.strip())[0] for n in ns if n != '_'}
    new = {n: f'z{k}' for k, n in enumerate(sorted(names))}
    return f'theorem {F.NAME}' + re.sub(r"(?<![\w.'])[^\W\d][\w']*", lambda m: new.get(m.group(0), m.group(0)), sig)


def flip(stmt):
    """a = b -> b = a for a conclusion with exactly one top-level relation; else None."""
    bs, concl = F.binders(stmt.split(F.NAME, 1)[1].strip())
    for rel in (' ⊣⊢ ', ' ↔ ', ' = '):
        if concl.count(rel) == 1 and not re.search(r'[∀∃→∧∨,:]|\bfun\b', concl):
            a, b = concl.split(rel)
            head = stmt[:stmt.rindex(concl)]
            return f'{head}{b.strip()}{rel}{a.strip()}'
    return None


def raw_embedded(snap_dir):
    """[(where, declaration text)]: non-theorem declarations of the raw source with a `by` block of some length in the body."""
    out = []
    for rel in sorted({str(r) for r in module_files(snap_dir).values()}):
        text = (snap_dir / rel).read_text(encoding='utf-8', errors='replace')
        for d in X.parse_file(text, rel)[1]:
            m = re.search(r':=\s*by\b(.*)', X.strip_comments(d['ground_truth_proof'] or ''), re.S)
            if d['kind'] != 'theorem' and m and len(''.join(m.group(1).split())) >= 2 * K.MIN_PROOF:
                out.append((f"{rel}:{d['line']}", text[d['start']:d['end']]))
    return out


def prompt_canary(guard, prompts, raw, snap_dir, seed=0):
    """L-a and L-b through the real guard: a clean set passes; a raw proof (re-wrapped, as a prompt would) and a raw test
    statement planted in one real prompt are refused, and so is a raw non-theorem declaration with its proof, in the file part
    and in the lookup part."""
    guard(prompts)
    rng, ids = random.Random(seed), sorted(prompts)
    test = sorted(i for i, t in raw.items() if t[1] in HELD)
    proofs = [i for i in sorted(raw) if len(K.norm(raw[i][3])) >= K.MIN_PROOF]
    stmts = [i for i in test if len(signature(raw[i][2])) >= K.MIN_PROOF]
    for what, i, text in (('proof', *(lambda i: (i, '\n  '.join(raw[i][3].split())))(rng.choice(proofs))),
                          ('statement', *(lambda i: (i, raw[i][2] + ' := by\n  sorry'))(rng.choice(stmts)))):
        k = rng.choice(ids)
        bad = [dict(m) for m in prompts[k]]
        bad[-1]['content'] = bad[-1]['content'].replace('```lean4\n', '```lean4\n' + text + '\n\n', 1)
        try:
            guard({**prompts, k: bad})
        except K.Leak:
            continue
        raise CanaryMiss(f'planted test {what} of {i} not caught')
    emb = raw_embedded(snap_dir)
    if not emb:
        return 'no embedded proof in this snapshot to plant'
    for mark in ('```lean4\n', 'Relevant declarations (statements only):\n'):
        (where, text), k = rng.choice(emb), rng.choice(ids)
        bad = [dict(m) for m in prompts[k]]
        if mark not in bad[-1]['content']:
            raise CanaryMiss(f'no place to plant in {k}')
        bad[-1]['content'] = bad[-1]['content'].replace(mark, mark + text + '\n\n', 1)
        try:
            guard({**prompts, k: bad})
        except K.Leak as e:
            if str(e).startswith('L-a'):
                continue
        raise CanaryMiss(f'planted embedded proof {where} not caught')
    return 'embedded proofs planted in file and lookup parts refused'


def dream_canary(lean_all, texts, raw, skip_back, seed=0, n=1, at=lambda item: None):
    """at(item) puts Lean in the scope of the item's place in its file. L-c and L-e: n renamed test theorems, n flipped ones, one proof citing a test theorem."""
    rng = random.Random(seed)
    test = [raw[i] for i in sorted(raw) if raw[i][1] in HELD]
    rng.shuffle(test)
    ok = lambda s: s and lean_all(F.by(s, 'sorry'), F.T_TACTIC)['ok']   # noqa: E731
    done, log = dict(renamed=0, flipped=0, cites=0), []
    for item in test:
        decl, s = item[0], as_dream(item[2])
        if not s:
            continue
        at(item)
        for kind, t in (('renamed', rename(s)), ('flipped', flip(s))):
            if done[kind] < n and ok(t):
                why = F.restates(lean_all, t, texts, skip_back)
                if not why or 'not decided' in why:
                    raise CanaryMiss(f'{kind} test theorem {decl} not caught ({why}): {t}')
                done[kind] += 1
                log.append((kind, decl, why))
        if not done['cites'] and ok(s):
            p = f':= by\n  intros; first | exact @_root_.{decl} | exact _root_.{decl} .. | (apply _root_.{decl} <;> assumption)'
            why = F.check_proof(lean_all, s, p, texts)
            if why and why.startswith('L-e'):
                done['cites'] = 1
                log.append(('cites', decl, why))
            elif why is None:
                raise CanaryMiss(f'proof citing {decl} accepted')
        if done['renamed'] >= n and done['flipped'] >= n and done['cites']:
            return log
    raise CanaryMiss(f'could not plant every case: {done}')


TRIVIAL = ('(n : Nat) : n = n', '(a b : Nat) (h : a = b) : b = a', '(n : Nat) : n + 0 = n', ': 2 + 2 = 4',
           '(a b : Nat) (h : a < b) : a ≤ b', '(p q : Prop) (h : p ∧ q) : p', '(p : Prop) (h : p) : p',
           '(a b c : Nat) (h : a < b) (k : b < c) : a < c', '(p : Prop) (h : 1 < 0) : p', '(xs : List Nat) : xs ++ [] = xs')


def filter_canary(statement_filter, proof_filter, raw, elaborates, seed=0, n_copy=10, n_real=5):
    """Section 6: 10 trivial statements and 10 renamed or flipped project theorems rejected, 5 real non-trivial project
    theorems (not in the stage's snapshot list given to the filter) with their proofs accepted.
    statement_filter(stmt, item) = the trivial and duplicate filters only (a rejection for another reason, such as naming no
    new constant, would hide a broken filter); proof_filter(stmt, proof, item) = trivial + proof check just before the
    theorem. item: the raw_theorems tuple, or None. Both return a reason or None."""
    rng, log = random.Random(seed), []
    for t in TRIVIAL:
        if not elaborates(f'theorem {F.NAME} {t}', None):      # e.g. a project notation took a variable's name
            raise CanaryMiss(f'filter canary: planted statement does not elaborate here: {t}')
        why = statement_filter(f'theorem {F.NAME} {t}', None)
        log.append(('trivial', t, why))
    pool = [raw[i] for i in sorted(raw) if raw[i][1] == 'wake']
    rng.shuffle(pool)
    copies = 0
    for item in pool:
        decl, s = item[0], as_dream(item[2])
        t = s and ((flip(s) if copies % 2 else None) or rename(s))
        if copies < n_copy and t and elaborates(t, item):
            log.append(('copy', decl, statement_filter(t, item)))
            copies += 1
    missed = [x for x in log if not x[2]]
    if missed or copies < n_copy:
        raise CanaryMiss(f'filter canary: {copies} copies planted, not rejected: {missed[:3]}')
    real = 0
    for item in pool:
        decl, proof, s = item[0], item[3], as_dream(item[2])
        if real < n_real and s and len(proof) > 80 and elaborates(s, item):
            why = proof_filter(s, proof, item)              # rejected ones are logged too: many would mean a filter too strict
            real += why is None
            log.append(('real', decl, why))
    if real < n_real:
        raise CanaryMiss(f'filter canary: only {real} of {n_real} real theorems pass')
    return log

"""D1: filters for proposed statements and their proofs (design section 1, steps 3-5; order A4).

Lean is reached only through `lean(decls, timeout) -> dict(ok, sorry, errors, output)`: elaborate the text in the
environment just after the seed declaration. The production one wraps N2's Repl (run_pilot.py); tests pass a stub.
Every filter returns None (keep) or a reason string; reasons are what the yield report counts.
"""
import re

from . import leak as K
from nsdt_fv.data.extract import find_body_start, statement_core

TACTICS = ('rfl', 'simp', 'simp_all', 'grind', 'aesop', 'decide', 'omega')      # C1's baseline list
STD_AXIOMS = {'propext', 'Classical.choice', 'Quot.sound'}
NAME = 'd1_dream'
MAX_PER_SHAPE = 3
T_TACTIC, T_LOOKUP, T_PROOF = 30, 60, 300
IDENT = re.compile(r"[^\W\d][\w'!?]*(?:\.[^\W\d][\w'!?]*)*")
BANNED = re.compile(r"\b(sorry|admit|axiom|unsafe|macro|elab|syntax|notation|instance|import|set_option|native_decide)\b")

# a proof may not contain further commands (they could print a forged answer or declare helpers)
COMMAND = re.compile(r'#(?:eval|print|check|reduce|exit)\b|^\s*(?:end|namespace|section|open|theorem|lemma|def|abbrev|'
                     r'example|attribute|variable|local|private|run_cmd)\b', re.M)


def parse_statement(text):
    """The model's output -> 'theorem d1_dream <binders> : <type>' or None. Exactly one theorem, no proof kept."""
    m = re.search(r'```(?:lean4?)?\s*\n(.*?)```', text.split('</think>')[-1], re.S)
    core = statement_core((m.group(1) if m else text.split('</think>')[-1]).strip())
    m = re.match(r"theorem\s+[^\s:({\[⦃]+", core)
    if not m or len(re.findall(r'^\s*(?:theorem|lemma|def|example)\b', core, re.M)) != 1:
        return None
    b = find_body_start(core, m.end())
    sig = core[m.end():b].strip()          # b None: the model gave no body
    if ':' not in sig or BANNED.search(sig):
        return None
    return f'theorem {NAME} {sig}'


def binders(sig):
    """Split '(a b : T) {c : U} : concl' -> ([(open, names, type)], conclusion)."""
    out, i, pairs = [], 0, {'(': ')', '{': '}', '[': ']', '⦃': '⦄'}
    while True:
        while i < len(sig) and sig[i].isspace():
            i += 1
        if i >= len(sig) or sig[i] not in pairs:
            break
        o, d, j = sig[i], 0, i
        while j < len(sig):
            d += sig[j] in pairs
            d -= sig[j] in pairs.values()
            j += 1
            if d == 0:
                break
        inner = sig[i + 1:j - 1]
        names, sep, ty = inner.partition(':')
        out.append((o, names.split() if sep else [], (ty if sep else inner).strip()))
        i = j
    return out, sig[i:].lstrip().removeprefix(':').strip()


def canonical(stmt):
    """Text normal form: one binder per variable, hypotheses sorted, bound variables numbered by first use. Reducible
    unfolding is left to Lean (the lookup in `duplicate`)."""
    sig = re.sub(r"^\s*theorem\s+[^\s:({\[⦃]+", '', statement_core(stmt)).strip()
    bs, concl = binders(sig)
    vars_ = {n for _, ns, _ in bs for n in ns} | {
        n for m in re.finditer(r'(?:[∀∃λ]|\bfun\b)\s*([^,:=↦]+)', sig) for n in re.findall(r"[^\W\d][\w']*", m.group(1))}

    def blank(s):
        return ''.join(IDENT.sub(lambda m: '?' if m.group(0).split('.')[0] in vars_ else m.group(0), s).split())

    hyps = sorted(((o, n, t) for o, ns, t in bs for n in (ns or [''])), key=lambda h: (h[0], blank(h[2])))
    num = {}

    def rename(s):
        def f(m):
            head, *rest = m.group(0).split('.')
            if head in vars_:
                head = num.setdefault(head, f'v{len(num)}')
            return '.'.join([head] + rest)
        return ''.join(IDENT.sub(f, s).split())

    concl = rename(concl)
    return concl + '|' + '|'.join(sorted(f'{o}{rename(n)}:{rename(t)}' for o, n, t in hyps))


def shape(stmt):
    """Constants kept, variables and numerals blanked."""
    return re.sub(r'\d+', '#', re.sub(r'\bv\d+\b', '?', canonical(stmt)))


def by(stmt, tac):
    return f'{stmt} := by\n  {tac}\n'


def closes(lean, stmt, tac, timeout):
    r = lean(by(stmt, tac), timeout)
    return r['ok'] and not r['sorry']


def elaborates(lean, stmt, new_names):
    r = lean(by(stmt, 'sorry'), T_TACTIC)
    if not r['ok']:
        return 'does not elaborate'
    r = lean(by(stmt, 'sorry') + consts_cmd('type'), T_TACTIC)
    names = constants(r['output'])
    if not r['ok'] or names is None:
        raise ToolMissing('constants of a statement not read: ' + ' '.join(r['errors'])[:200])
    # a constructor, field or recursor counts for its parent declaration
    if not any('.'.join(n.split('.')[:k]) in new_names for n in names for k in range(1, n.count('.') + 2)):
        return 'no constant new in the stage'
    return None


# prints the constants of d1_dream's type or proof term, following the helper lemmas Lean makes itself (d1_dream.*)
CONSTS = """open Lean Elab Command in
#eval show CommandElabM Unit from do
  let env ← getEnv
  let root := (← getCurrNamespace) ++ `{name}
  let some c0 := env.find? root | throwError "no constant"
  let some e0 := {field} | throwError "no proof term"
  let mut todo := [e0]
  let mut seen : NameSet := {{}}
  for _ in [0:100000] do
    match todo with
    | [] => break
    | e :: rest =>
      todo := rest
      for m in e.getUsedConstants do
        unless seen.contains m do
          seen := seen.insert m
          if root.isPrefixOf m then
            if let some c := env.find? m then
              todo := c.type :: (c.value?.getD c.type) :: todo
  unless todo.isEmpty do throwError "too many constants"
  logInfo ("D1CONSTS " ++ String.intercalate " " (seen.toList.map toString) ++ " D1END")
"""


def consts_cmd(field):
    """field: 'type' or 'value' (the proof term; an error if Lean doesn't give it)."""
    # no short names like `pure` in CONSTS: a project's open namespaces can redefine them (Iris.BI does)
    e = 'some c0.type' if field == 'type' else 'c0.value?'
    return CONSTS.format(name=NAME, field=e)


def constants(output):
    """The names printed by consts_cmd, or None if it printed nothing."""
    m = re.search(r'D1CONSTS (.*?) D1END', output, re.S)
    return m.group(1).split() if m else None


# a goal each tactic must close; one that can't is not usable in this project
PROBES = {'rfl': '(n : Nat) : n = n', 'simp': '(n : Nat) : n + 0 = n', 'simp_all': '(a b : Nat) (h : a = b) : b = a',
          'grind': '(a b : Nat) (h : a = b) : b = a', 'aesop': '(p q : Prop) (h : p ∧ q) : q ∧ p', 'decide': ': 2 < 3',
          'omega': '(a b : Nat) (h : a < b) : a ≤ b'}
REQUIRED = ('rfl', 'simp', 'simp_all', 'decide', 'omega')
LOOKUPS = ('exact?', 'std_exact?')          # std4 of Lean 4.6 has the second name
LOOKUP_GOAL = '(a b : Nat) : a + b = b + a'


class ToolMissing(RuntimeError):
    pass


def usable_tactics(lean, required=REQUIRED):
    """Known-answer check before any filtering: an unknown tactic would otherwise look like 'does not close'.
    -> (usable triviality tactics, lookup tactic); refuses the project if a required one fails its goal."""
    ok = {t for t, g in PROBES.items() if closes(lean, f'theorem {NAME} {g}', t, T_LOOKUP)}
    if set(required) - ok:
        raise ToolMissing(f'tactics not usable here: {sorted(set(required) - ok)}')
    if lean(by(f'theorem {NAME} : 1 = 2', 'rfl'), T_TACTIC)['ok']:
        raise ToolMissing('a false statement was accepted')
    look = next((t for t in LOOKUPS if closes(lean, f'theorem {NAME} {LOOKUP_GOAL}', t, T_LOOKUP)), None)
    if look is None:
        raise ToolMissing('no library lookup tactic is usable here')
    return tuple(t for t in TACTICS if t in ok), look


def duplicate(lean, stmt, snapshot_canon, dream_canon, look='exact?', symm=()):
    """symm: the project's own symmetry lemmas (config: lean.symm_lemmas), for relations the `symm` tactic doesn't know."""
    c = canonical(stmt)
    if c in snapshot_canon:
        return 'duplicate of a snapshot theorem'
    if c in dream_canon:
        return 'duplicate of a dream'
    for tac in (f'intros; {look}', f'intros; symm; {look}', *(f'intros; apply {x}; {look}' for x in symm)):
        if closes(lean, stmt, tac, T_LOOKUP):
            return 'duplicate: one existing theorem closes it'
    return None


def trivial(lean, stmt, tactics=TACTICS):
    """tactics: usable_tactics(lean). stmt must have passed `elaborates`."""
    for t in tactics:
        if closes(lean, stmt, t, T_TACTIC) or closes(lean, stmt, f'intros; {t}', T_TACTIC):
            return f'trivial: {t}'
    for t in tactics:
        if t == 'rfl':
            continue
        if closes(lean, stmt, f'intros; exfalso; {t}', T_TACTIC):
            return f'contradictory hypotheses: {t}'
    return None


# `apply` comes first: when a hypothesis is missing, `exact t ..` logs an error and still ends `first`, which would hide the
# alternatives after it. For the same reason every test theorem gets its own copy of the goal (closed_by).
CLOSE = ('(apply {t} <;> assumption)', '(apply ({t} ..).symm <;> assumption)', 'exact {t} ..', 'exact ({t} ..).symm',
         'simpa using {t} ..')


def undecided(r):
    return any(e.startswith('timeout') or 'exit code' in e for e in r['errors'])


def line_for(t):
    return 'intros; first | ' + ' | '.join(x.format(t=t) for x in CLOSE)


def which_close(lean_all, source, goals):
    """goals: {label: (statement, tactic line)}, checked one by one after `source` in a single call.
    -> (labels Lean closes, undecided?)"""
    back = {d: by(st, tac) for d, (st, tac) in goals.items()}
    r = lean_all(source + ''.join(back.values()), T_PROOF)
    bad, line, out = {e[0] for e in r.get('error_lines', [])}, source.count('\n') + 1, []
    for d, b in back.items():
        n = b.count('\n')
        if not bad & set(range(line, line + n)):
            out.append(d)
        line += n
    return out, undecided(r)


def closed_from(lean_all, source, names):
    """Test theorems Lean closes from `source` (a theorem called d1_dream, with its proof) by the L-c line."""
    return which_close(lean_all, source, {d: (f'theorem {NAME}_b{k} : type_of% @_root_.{d}', line_for(NAME))
                                          for k, d in enumerate(names)})


def closed_by(lean_all, stmt, names):
    """Test theorems from which Lean closes `stmt` by the L-c line. Controls: a goal its own hypothesis closes must be
    closed, and `False` must not be."""
    goals = {d: (re.sub(rf'^theorem {NAME}\b', f'theorem {NAME}_f{k}', stmt), line_for('_root_.' + d))
             for k, d in enumerate(names)}
    goals['+'] = (f'theorem {NAME}_c1 (p q : Prop) (h : q → p) (k : q) : p', line_for('h'))
    goals['-'] = (f'theorem {NAME}_c2 (p : Prop) (h : p) : False', line_for('h'))
    out, und = which_close(lean_all, '', goals)
    if not und and ('+' not in out or '-' in out):
        raise ToolMissing('the L-c check does not run here (is `simpa` imported?)')
    return [d for d in out if d != '+'], und


def self_closing(lean_all, texts):
    """Test theorems that close from `True`, i.e. by definition: they would 'follow' from any dream, so the backward
    direction of L-c leaves them out (text match and the forward direction still apply). Once per stage."""
    names = [t['decl'].split('~')[0] for t in K.held(texts).values() if '«' not in t['decl']]
    out, und = closed_from(lean_all, f'theorem {NAME} : True := trivial\n', names)
    if und or (names and len(out) == len(names)):
        raise ToolMissing('L-c baseline not measured')
    return frozenset(out)


def restates(lean_all, stmt, texts, skip_back=frozenset()):
    """L-c. Normalized match first; then Lean, both directions, against every test theorem of the stage in one call each.
    skip_back: self_closing(...). lean_all: the environment with the whole project imported, so the real test constants are used. A test theorem Lean
    can't name there is compared by text only and counted by `lc_coverage`."""
    held = {t['decl'].split('~')[0]: t['statement'] for t in K.held(texts).values()}
    c = canonical(stmt)
    for d, t in held.items():
        if canonical(t) == c:
            return f'L-c equal {d}'
    names = [d for d in held if '«' not in d]
    if not names:
        return None
    got, und = closed_by(lean_all, stmt, names)
    if got:
        return f'L-c restates {got[0]}'
    if und:
        return 'L-c not decided (Lean timeout or crash)'
    # control: the statement must follow from itself by the same line
    ctl = by(re.sub(rf'^theorem {NAME}\b', f'theorem {NAME}_ctl', stmt),
             line_for(NAME))
    if not lean_all(by(stmt, 'sorry') + ctl, T_PROOF)['ok']:
        return 'L-c not decided (failed control)'
    got, und = closed_from(lean_all, by(stmt, 'sorry'), [d for d in names if d not in skip_back])
    if und:
        return 'L-c not decided (Lean timeout or crash)'
    return f'L-c a test theorem follows from it: {got[0]}' if got else None


def lc_coverage(lean_all, texts):
    """Test theorems whose constant Lean finds -> (found, all names)."""
    names = [t['decl'].split('~')[0] for t in K.held(texts).values()]
    r = lean_all(''.join(f'#check @_root_.{n}\n' for n in names), T_PROOF)
    bad = {e[0] for e in r.get('error_lines', [])}
    return [n for k, n in enumerate(names, 1) if k not in bad], names


def check_proof(lean, stmt, proof, texts):
    """None if the kernel accepts the proof without sorry, on the standard axioms, using no test theorem."""
    if BANNED.search(proof) or COMMAND.search(proof):
        return 'proof: banned word'
    # as n2_check: a proof by cases (`| a => ..`) starts on its own line, or Lean rejects the later cases
    text = stmt + (' ' if proof.startswith(':=') else '\n') + proof + '\n'
    r = lean(text, T_PROOF)
    if not r['ok']:
        return 'proof fails'
    if r['sorry']:
        return 'proof: sorry'
    a = lean(text + f'#print axioms {NAME}\n', T_PROOF)['output']
    m = re.search(r'depends on axioms: \[(.*?)\]', a, re.S)
    if m:
        if {x.strip() for x in m.group(1).split(',')} - STD_AXIOMS:
            return 'proof: non-standard axiom'
    elif 'does not depend on any axioms' not in a:
        return 'proof: axioms not read'
    r = lean(text + consts_cmd('value'), T_PROOF)
    names = constants(r['output'])
    if undecided(r):
        return 'proof: constants not read (Lean timeout or crash)'
    if not r['ok'] or names is None:        # the proof itself passed, so the reading command is broken: refuse the run
        raise ToolMissing('constants of a proof not read: ' + ' '.join(r['errors'])[:200])
    return K.uses_test(names, texts)

"""(Copied unchanged from Ben Goertzel's C2_colab_v2.ipynb, cell c1_extract.py. In C2 it serves the snapshot
declaration index for curated/retrieved context and the parsing of model answers; C1's stream itself comes from the
pod extraction of task t-2026-12-19-nsdt-fv-c1.)
Source-level extraction of Lean 4 declarations for the C1 stream.

For every declaration of a project source tree: kind, qualified name, statement text (from the keyword up to the
top-level `:=`, the benchmark's `thm_stmt` convention), proof text (from `:=`, the benchmark's `ground_truth_proof`
convention), file and line, imports, enclosing namespaces and `open`s, and the project names its statement and proof
mention. Version-independent (no Lean needed); validated against the benchmark's own task records, and every sampled
obligation is re-checked in its snapshot by the benchmark's checker (T7).
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

DECL_KW = ('theorem', 'lemma', 'def', 'abbrev', 'instance', 'structure', 'class', 'inductive', 'coinductive',
           'example', 'axiom', 'opaque', 'irreducible_def')
MODIFIERS = ('private', 'protected', 'noncomputable', 'nonrec', 'partial', 'unsafe', 'scoped', 'local', 'public')
END_KW = set(DECL_KW) | set(MODIFIERS) | {
    'set_option', 'open', 'namespace', 'section', 'end', 'variable', 'universe', 'universes', 'attribute', 'macro',
    'macro_rules', 'syntax', 'notation', 'infix', 'infixl', 'infixr', 'prefix', 'postfix', 'elab', 'elab_rules',
    'declare_syntax_cat', 'initialize', 'builtin_initialize', 'deriving', 'export', 'mutual', 'omit', 'include',
    'alias', 'run_cmd', 'add_decl_doc', 'library_note', 'suppress_compilation', 'compile_inductive', 'assert_not_exists',
    'import', 'noncomputable', 'unseal', 'seal', 'register_simp_attr', 'grind_pattern', 'variable?'}
DECL_RE = re.compile(r'^(?P<indent>[ \t]*)(?P<pre>(?:(?:omit|include|open|variable|set_option)\b[^\n]*?\sin\s+)*)(?P<attrs>(?:@\[[^\n]*?\]\s*)*)(?P<mods>(?:(?:' + '|'.join(MODIFIERS) +
                     r')\s+)*)(?P<kw>' + '|'.join(DECL_KW) + r')\b(?P<rest>.*)$')
IDENT_RE = re.compile(r"(?<![\w.'?!])((?:[A-Za-z_\u0370-\u03ff\u1f00-\u1fff][\w'!?\u0370-\u03ff\u2080-\u209c]*)"
                      r"(?:\.[A-Za-z_\u0370-\u03ff][\w'!?\u0370-\u03ff\u2080-\u209c]*)*)")


def strip_comments(text):
    """Replace comments with spaces (keeping offsets and newlines), so scanning ignores them."""
    out = list(text)
    i, n, depth = 0, len(text), 0
    in_str = False
    while i < n:
        c = text[i]
        if depth == 0 and not in_str and c == '"':
            in_str = True
            i += 1
            continue
        if in_str:
            if c == '\\':
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if text.startswith('/-', i):
            depth += 1
            out[i] = out[i + 1] = ' '
            i += 2
            continue
        if depth > 0:
            if text.startswith('-/', i):
                depth -= 1
                out[i] = out[i + 1] = ' '
                i += 2
                continue
            if c != '\n':
                out[i] = ' '
            i += 1
            continue
        if text.startswith('--', i):
            while i < n and text[i] != '\n':
                out[i] = ' '
                i += 1
            continue
        i += 1
    return ''.join(out)


def _top_level_assign(s, start):
    """Index of the first `:=` at bracket depth 0 at or after `start` in comment-free text s, else -1. Also stops at a
    top-level line beginning with `|` (pattern-matching definitions) and returns -(index+2) for it."""
    depth = 0
    match_open = False               # a `match`/`fun` in the statement owns the `|` alternatives that follow
    pending = 0                      # `let x := v` / `have h := p` inside a statement own the next top-level :=
    i, n = start, len(s)
    opens, closes = '([{⟨⦃⟦', ')]}⟩⦄⟧'
    while i < n:
        c = s[i]
        if c in opens:
            depth += 1
        elif c in closes:
            depth = max(0, depth - 1)
        elif depth == 0 and re.match(r'(?:let|have|letI|haveI)\s', s[i:i + 6]) and (i == 0 or not (s[i - 1].isalnum() or s[i - 1] in "_.'")):
            # a monadic `let x ← e` (inside `do`) has no `:=` of its own
            seg = re.split(r'[;\n]', s[i:i + 400], maxsplit=1)[0]
            if not ('←' in seg and (':=' not in seg or seg.index('←') < seg.index(':='))):
                pending += 1
        elif depth == 0 and re.match(r'match\s', s[i:i + 6]) and (i == 0 or not (s[i - 1].isalnum() or s[i - 1] in "_.'")):
            match_open = True
        elif depth == 0 and re.match(r'(?:fun|λ)\s*\|', s[i:i + 12]) and (i == 0 or not (s[i - 1].isalnum() or s[i - 1] in "_.'")):
            match_open = True           # `fun | pat => ...` owns its alternatives; `fun x => ...` does not
        elif depth == 0 and c == '|' and not match_open and not s.startswith('||', i) and (i == 0 or s[i - 1] in ' \t') \
                and '=>' in s[i:(s.find('\n', i) if s.find('\n', i) >= 0 else n)]:
            # equation-compiler proof on the statement's own line: `theorem t : T | pat => rfl`
            return -(i + 2)
        elif depth == 0 and s.startswith('where', i) and (i == 0 or s[i - 1] in ' \t\n') and \
                (i + 5 >= n or s[i + 5] in ' \t\n'):
            # structure-instance proofs (`theorem t : C x where field := ...`): the statement ends before `where`
            return -(i + 2)
        elif depth == 0 and s.startswith(':=', i):
            if pending:
                pending -= 1
                i += 2
                continue
            return i
        elif depth == 0 and c == '\n':
            j = i + 1
            while j < n and s[j] in ' \t':
                j += 1
            if j < n and s[j] == '|' and not s.startswith('||', j) and not match_open:
                return -(i + 2)
            if s.startswith('where', j) and (j + 5 >= n or not s[j + 5].isalnum()):
                return -(i + 2)
        i += 1
    return -1


def parse_file(text, rel_path=''):
    """Declarations of one file, in order, with namespace context."""
    clean = strip_comments(text)
    lines = text.split('\n')
    clines = clean.split('\n')
    offs = [0]
    for l in lines:
        offs.append(offs[-1] + len(l) + 1)
    imports = [l.strip() for l in clines if l.strip().startswith('import ')]
    ns, scopes, opens = [], [], []
    decls = []
    i, n = 0, len(lines)
    mutual_depth = 0
    mutual_members = []          # declarations of each open `mutual` block (they need the rest of the block)
    while i < n:
        cl = clines[i]
        st = cl.strip()
        if not st:
            i += 1
            continue
        # scope commands; strip leading attributes and modifiers (`noncomputable section Real`, `public section`)
        sc = re.sub(r'^(?:@\[[^\]]*\]\s*)*(?:(?:noncomputable|public|private|protected)\s+)*', '', st)
        words = sc.split()
        head = words[0] if words else st.split()[0]
        if head == 'namespace' and len(words) > 1:
            parts = words[1].split('.')
            ns += parts
            scopes.append(('ns', words[1], len(parts)))
            i += 1
            continue
        if head == 'section':
            scopes.append(('sec', words[1] if len(words) > 1 else '', 0))
            i += 1
            continue
        if head == 'mutual':
            mutual_depth += 1
            mutual_members.append([])
            i += 1
            continue
        if head == 'end' and words == ['end'] and mutual_depth:
            mutual_depth -= 1
            block_end = offs[i + 1] if i + 1 < len(offs) else len(text)
            for d in mutual_members.pop():
                d['mutual_end'] = block_end
            i += 1
            continue
        if head == 'end':
            name = words[1] if len(words) > 1 else ''
            # pop up to and including the scope this `end` names (unnamed `end` closes the innermost scope)
            for k in range(len(scopes) - 1, -1, -1):
                if not name or scopes[k][1] == name:
                    for kind, nm, cnt in scopes[k:][::-1]:
                        if kind == 'ns':
                            del ns[len(ns) - cnt:]
                    del scopes[k:]
                    break
            i += 1
            continue
        if head == 'open':
            opens.append(('.'.join(ns), [w for w in st.split()[1:] if w not in ('in', 'scoped', 'hiding', 'renaming')]))
        m = DECL_RE.match(cl)
        if m and (len(m.group('indent')) == 0 or mutual_depth):
            kw = m.group('kw')
            rest = m.group('rest').strip()
            name = ''
            if kw not in ('example', 'instance') or (kw == 'instance' and rest and not rest.startswith((':', '[', '(', '{'))):
                nm = re.match(r"([^\s:({\[⦃]+)", rest)
                name = nm.group(1) if nm else ''
                if kw == 'instance' and name in ('priority', ''):
                    name = ''
            # declaration extends until the next top-level command at column 0 (or same indent inside mutual)
            j = i + 1
            base = len(m.group('indent'))
            while j < n:
                l2 = clines[j]
                if l2.strip():
                    ind = len(l2) - len(l2.lstrip())
                    w = l2.strip().split()[0]
                    w0 = w.split('(')[0]
                    if ind <= base and (w0 in END_KW or w.startswith('@[') or w.startswith('#') or
                                        DECL_RE.match(l2) is not None):
                        break
                    if ind == 0 and base == 0 and not w.startswith(('|', ')', ']', '}', '⟩', '·', '<;>')) and w0 not in (
                            'termination_by', 'decreasing_by', 'where', 'with', 'deriving'):
                        # an unindented line that is not a continuation keyword also ends the declaration
                        if w0 in END_KW or re.match(r'^[A-Za-z_]', w) is None:
                            break
                j += 1
            # trim trailing blank lines
            k = j
            while k > i + 1 and not clines[k - 1].strip():
                k -= 1
            # the statement starts at the attributes, modifiers and `omit ... in` prefixes (the benchmark's thm_stmt
            # convention), including attribute lines and `... in` lines directly above the declaration
            start_off = offs[i] + len(m.group('indent'))
            pre = m.group('pre')
            if pre and not pre.lstrip().startswith(('omit', 'include')):
                start_off += len(pre)          # `set_option ... in` / `open ... in` stay in the file prefix
            p = i - 1
            while p >= 0 and clines[p].strip() and (clines[p].strip().startswith('@[') or (
                    clines[p].strip().split()[0] in ('omit', 'include') and clines[p].rstrip().endswith(' in'))):
                start_off = offs[p] + (len(clines[p]) - len(clines[p].lstrip()))
                p -= 1
            end_off = offs[k] - 1 if k < len(offs) else len(text)
            end_off = max(end_off, start_off)
            seg_clean = clean[start_off:end_off]
            a = _top_level_assign(seg_clean, 0)
            if a >= 0:
                cut = a
            elif a < -1:
                cut = -(a + 2)
            else:
                cut = None
            if cut is not None:
                stmt = text[start_off:start_off + cut].rstrip()
                proof_raw = text[start_off + cut:end_off]
                lead = len(proof_raw) - len(proof_raw.lstrip())
                sep = text[start_off + len(stmt):start_off + cut] + proof_raw[:lead]
                proof = proof_raw.strip()
            else:
                stmt, proof, sep = text[start_off:end_off].rstrip(), '', ''
            qual = name
            if name.startswith('_root_.'):
                qual = name[len('_root_.'):]
            elif name:
                qual = '.'.join(ns + [name])
            decls.append({'kind': 'theorem' if kw == 'lemma' else kw, 'keyword': kw, 'name': qual, 'local_name': name,
                          'namespace': '.'.join(ns), 'opens': [o for s_, os_ in opens for o in os_],
                          'thm_stmt': stmt, 'ground_truth_proof': proof, 'stmt_proof_sep': sep,
                          'rel_path': rel_path, 'line': i + 1,
                          'attrs': m.group('attrs').strip(), 'modifiers': m.group('mods').split(),
                          'prefix': m.group('pre').strip(),
                          'noncomputable': 'noncomputable' in m.group('mods'),
                          'start': start_off, 'end': end_off, 'mutual_end': None})
            if mutual_depth and mutual_members:
                mutual_members[-1].append(decls[-1])
            i = max(j, i + 1)
            continue
        i += 1
    return imports, decls


def parse_tree(root, exclude=('.lake', 'lake-packages', '.git', 'build')):
    """All declarations of all .lean files under root (paths relative to root)."""
    root = Path(root)
    files, out = {}, []
    for p in sorted(root.rglob('*.lean')):
        if any(part in exclude for part in p.relative_to(root).parts):
            continue
        rel = str(p.relative_to(root))
        try:
            text = p.read_text(encoding='utf-8')
        except Exception:
            continue
        imports, decls = parse_file(text, rel)
        files[rel] = {'imports': imports, 'n_decls': len(decls)}
        for d in decls:
            d['imports'] = imports
        out += decls
    return files, out


def norm_ws(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def stmt_hash(d):
    return hashlib.sha1(norm_ws(d['thm_stmt']).encode()).hexdigest()[:16]


def resolve_deps(decls):
    """Project names mentioned in each declaration's statement and proof, resolved through namespaces and opens.
    Adds 'deps_stmt', 'deps_proof' (sorted lists of qualified names) to every declaration."""
    names = {d['name'] for d in decls if d['name']}
    for d in decls:
        nsparts = d['namespace'].split('.') if d['namespace'] else []
        prefixes = ['.'.join(nsparts[:k]) for k in range(len(nsparts), 0, -1)] + [o for o in d['opens']] + ['']
        for field, key in (('thm_stmt', 'deps_stmt'), ('ground_truth_proof', 'deps_proof')):
            found = set()
            for ident in IDENT_RE.findall(strip_comments(d[field] or '')):
                for p in prefixes:
                    cand = f'{p}.{ident}' if p else ident
                    if cand in names and cand != d['name']:
                        found.add(cand)
                        break
            d[key] = sorted(found)
    return decls
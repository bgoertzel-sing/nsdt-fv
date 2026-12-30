"""D1: the one Lean environment dreams are filtered and checked in: every built module of the snapshot imported, then the
scope commands (namespace, section, open, variable, universe, set_option, local notation) of the seed's file up to the
seed. Test theorems exist there; a proof that uses one is dropped by L-e."""
import re

from .view import X, module_files

SCOPE = re.compile(r'^(?:(?:noncomputable|public)\s+)?(?:namespace|section|end|open|variable|universe|universes|set_option|'
                   r'local\s+(?:notation|infix[lr]?|prefix|postfix))\b')


def header(project, extra=()):
    """Imports of every module of the project that has an .olean, plus extra ones (config: lean.extra_imports)."""
    libs = [project / '.lake/build/lib/lean', project / '.lake/build/lib']
    mods = [m for m in sorted(module_files(project)) if any((l / (m.replace('.', '/') + '.olean')).exists() for l in libs)]
    if not mods:
        raise RuntimeError(f'{project}: no built module')
    return ''.join(f'import {m}\n' for m in [*mods, *extra])


def scope(raw, pos):
    """Scope commands of raw[:pos]; a command runs to the next line that starts in column 0."""
    cmds, cur = [], []
    for l in X.strip_comments(raw[:pos]).split('\n'):
        if l.strip() and not l[0].isspace():
            cmds.append('\n'.join(cur))
            cur = [l]
        else:
            cur.append(l)
    cmds.append('\n'.join(cur))
    return ''.join(c.rstrip() + '\n' for c in cmds if SCOPE.match(c) and not re.search(r'\bin\s*$', c.split('\n')[0]))

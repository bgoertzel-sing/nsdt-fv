#!/usr/bin/env python3
"""N2 lean-mlir prep (new, not a copy): size of what 'lake build' must compile in a snapshot when no cache is
available. Resolves the import closure of the given root modules over the snapshot's source tree and its packages
(.lake/packages/<pkg>, module path = file path under the package root or its lean_lib srcDir), counts modules per
package, and how many of them already have an .olean under the package's .lake/build/lib(/lean) (built so far).
Usage: lm_closure.py <snapshot dir> <root module>...   -> JSON on stdout (counts only)
"""
import json
import os
import re
import sys
from pathlib import Path

d = Path(sys.argv[1])
roots = sys.argv[2:]
IMP = re.compile(r'^\s*(?:public\s+)?(?:meta\s+)?import\s+(?:all\s+)?([^\n]+)', re.M)


def pkg_dirs():
    out = [('<root>', d)]
    pk = d / '.lake' / 'packages'
    if pk.is_dir():
        out += [(p.name, p) for p in sorted(pk.iterdir()) if p.is_dir()]
    # path packages inside the repository (lean-mlir: LeanMLIR, Blase, TacBench, SexprPBV)
    for p in sorted(d.iterdir()):
        if p.is_dir() and (p / 'lakefile.toml').exists() or (p / 'lakefile.lean').exists():
            out.append((p.name, p))
    return out


index = {}
for name, root in pkg_dirs():
    for f in root.rglob('*.lean'):
        rel = f.relative_to(root)
        if rel.parts[0] in ('.lake', 'lake-packages') or rel.name.startswith('lakefile'):
            continue
        if name == '<root>' and rel.parts[0] in [n for n, _ in pkg_dirs() if n != '<root>']:
            continue
        mod = '.'.join(rel.with_suffix('').parts)
        index.setdefault(mod, (name, f, root))


def imports(f):
    txt = f.read_text(errors='replace')
    txt = re.sub(r'/-.*?-/', '', txt, flags=re.S)
    head = []
    for ln in txt.splitlines():
        s = ln.strip()
        if not s or s.startswith('--') or s.startswith('prelude') or s.startswith('module'):
            continue
        m = re.match(r'(?:public\s+)?(?:meta\s+)?import\s+(?:all\s+)?(.+)', s)
        if not m:
            break
        head += m.group(1).split()
    return head


seen, todo, missing = set(), list(roots), set()
while todo:
    m = todo.pop()
    if m in seen:
        continue
    seen.add(m)
    if m not in index:
        missing.add(m)
        continue
    todo += imports(index[m][1])
per, built = {}, {}
for m in seen:
    if m not in index:
        continue
    name, f, root = index[m]
    per[name] = per.get(name, 0) + 1
    o = [root / '.lake' / 'build' / 'lib' / 'lean' / (m.replace('.', '/') + '.olean'),
         root / '.lake' / 'build' / 'lib' / (m.replace('.', '/') + '.olean')]
    if name == '<root>' or (root.parent.name != 'packages'):
        o += [d / '.lake' / 'build' / 'lib' / 'lean' / (m.replace('.', '/') + '.olean')]
    if any(x.exists() for x in o):
        built[name] = built.get(name, 0) + 1
print(json.dumps({'roots': roots, 'modules_in_closure': sum(per.values()), 'per_package': per,
                  'built_now': built, 'n_built_now': sum(built.values()),
                  'unresolved_imports': len([x for x in missing if not x.startswith(('Init', 'Lean', 'Std', 'Lake'))]),
                  'unresolved_examples': sorted(x for x in missing if not x.startswith(('Init', 'Lean', 'Std', 'Lake')))[:10]},
                 indent=1))

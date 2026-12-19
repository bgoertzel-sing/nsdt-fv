#!/usr/bin/env python3
"""C0 fast checker: split of the benchmark's Lean file into a cacheable prefix and a per-candidate tail.

The tail starts at the theorem statement, moved back over anything that belongs to the theorem's own command and so
cannot be elaborated without it (review 1 of t-2026-12-18-nsdt-fv-c0, finding 2):
- attribute lines `@[...]`, declaration modifiers on their own line, full-line comments and block/doc comments
  directly before the statement;
- command modifiers ending in `in` (`omit [..] in`, `include .. in`, `variable .. in`, `open .. in`,
  `set_option .. in`), which scope over the next command (clean tasks 138 and 144);
- an unclosed `mutual` block: when the statement is inside one, the tail starts at its `mutual` line, because a
  REPL cannot elaborate half a mutual block (capless-lean tasks 91-94 and 96-101).
No Lean dependency, so the split is unit-tested (nsdt_fv/tests/test_C0_split.py).
"""
import re

MOD_IN = re.compile(r'^\s*(omit|include|variable|open|set_option|attribute)\b.*\bin\s*$')
MOD_ONLY = re.compile(r'^\s*((private|protected|noncomputable|unsafe|partial|nonrec)\s*)+$')
MUTUAL = re.compile(r'^\s*mutual\s*$', re.M)
BARE_END = re.compile(r'^\s*end\s*$', re.M)


def _comment_start(s):
    """Start of the block comment that ends s (Lean block comments nest), or None if unbalanced."""
    toks = sorted([(m.start(), 1) for m in re.finditer(r'/-', s)] + [(m.start(), -1) for m in re.finditer(r'-/', s)])
    depth = 0
    for pos, kind in reversed(toks):
        if kind == -1:
            if pos > 0 and s[pos - 1] == '/':   # the '-/' inside '/-/' is not a closer
                continue
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                return pos
    return None


def _peel_point(prefix):
    """Index where the material belonging to the next command starts, or None if the prefix ends with a complete
    command."""
    s = prefix.rstrip()
    if not s:
        return None
    last = s[s.rfind('\n') + 1:]
    ls = last.strip()
    if s.endswith('-/'):
        i = _comment_start(s)
        if i is None:
            return None
        j = s.rfind('\n', 0, i) + 1
        if s[j:i].strip():            # the comment starts after code on its line: leave it
            return None
        return j
    if ls.startswith('--') or (ls.startswith('@[') and ls.endswith(']')) or MOD_IN.match(last) or MOD_ONLY.match(last):
        return len(s) - len(last)
    return None


def split_file(content, stmt):
    """-> (prefix, tail, split_ok, how). how lists the adjustments made ('peel', 'mutual')."""
    idx = content.rfind(stmt)
    if idx <= 0:
        return '', content, False, []
    prefix, tail, how = content[:idx], content[idx:], []
    while True:
        cut = _peel_point(prefix)
        if cut is None:
            break
        prefix, tail = prefix[:cut], prefix[cut:] + tail
        if 'peel' not in how:
            how.append('peel')
    opens = list(MUTUAL.finditer(prefix))
    if opens:
        m = opens[-1].start()
        if not BARE_END.search(prefix, opens[-1].end()):
            prefix, tail = prefix[:m], prefix[m:] + tail
            how.append('mutual')
            while True:                    # the mutual block's own attributes/comments go with it
                cut = _peel_point(prefix)
                if cut is None:
                    break
                prefix, tail = prefix[:cut], prefix[cut:] + tail
    return prefix, tail, True, how

#!/usr/bin/env python3
"""N1: finer-grained obligations from the wake and test proofs of the C1 development stream (pod side).

Kinds (definitions, plan 8.2 C2 fallback 'finer-grained obligations'):
  have    a local lemma: a 'have [name] [binders] : T := proof' tactic anywhere in a tactic proof. Statement: the
          hypotheses of the goal in which the 'have' is run, the have's own binders, and T as written in the source.
          Ground-truth piece: the have's proof (tactic block or term).
  branch  a goal opened by the proof and closed by a structuring tactic's body: the body of 'case t =>', 'next =>'
          or a focusing dot '.'. Statement: the focused goal (the goal before the body's first tactic). Piece: the
          body.
  step    a tactic-state goal of the top-level tactic sequence: for top-level tactic i >= 1 with exactly one goal
          before it, the statement is that goal and the piece is the source from tactic i to the end of the proof.
Statements are made standalone: hypotheses become binders (inaccessible names renamed, 'inst' hypotheses become
instance binders, auto-bound universes 'u_n' become explicit universe parameters), the target is the goal's target.
Goals are printed with pp.proofs true. A candidate is skipped with a cause when it cannot be made standalone
(several goals, a let-bound hypothesis, a metavariable, an elided proof). Every remaining candidate is checked
in its snapshot, in the environment just before its parent declaration (the parent's file prefix, as C1's T7):
'theorem n1_<hash> ... := <piece>' must elaborate with no error and no sorry ('pass'). Passing candidates then
get the plan's baseline tactic list (section 7: rfl, simp, simp_all, omega, decide, grind, aesop, each as the
whole proof, 30 s for the list), which tags them trivial.

Modes:
  extract  all wake/test obligations of the C1 stream (obligations.jsonl), resumable per parent obligation
           (rows.jsonl; a 'parent_done' row closes each parent). Output rows carry statement and piece text and
           stay on the pod; the repository gets ids, hashes, counts and results (n1_collect.py).
  recheck  a fresh REPL re-checks a list of items (--items JSONL with id, snapshot, file, prefix_len, statement,
           proof_text): the seeded-200 provability sample.
Uses C1's checker machinery (c1_check.py: Repl, placement, the chunked environment, errors, sorry test).
Usage: n1_finer.py extract --out DIR --workers N [--snapshots a,b] [--limit K]
       n1_finer.py recheck --items F --out DIR --workers N
"""
import argparse
import hashlib
import json
import os
import queue
import re
import sys
import threading
import time
import traceback
from pathlib import Path

C1 = Path(os.environ.get('C1', os.path.expanduser('~/c1')))
sys.path.insert(0, str(C1 / 'bin'))
try:
    import c1_check as cc  # noqa: E402  (pod side; the pure functions below are tested without it)
except ImportError:  # pragma: no cover
    cc = None

EXTRACT_TIMEOUT, CHECK_TIMEOUT = 300, 60
PARENT_CAP = float(os.environ.get('N1_PARENT_CAP', '900'))   # seconds of candidate checks per parent obligation
# printing options for the goals (one 'set_option ... in' each); N1_PP overrides, comma-separated
PP = [x.strip() for x in os.environ.get('N1_PP', 'pp.proofs true').split(',') if x.strip()]
SUP = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹', '0123456789')
OPEN, CLOSE = '([{⟨⦃', ')]}⟩⦄'


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def depth0_find(s, pat, start=0):
    """index of the first occurrence of pat at bracket depth 0, or -1"""
    d = 0
    i = start
    while i < len(s):
        c = s[i]
        if c in OPEN:
            d += 1
        elif c in CLOSE:
            d -= 1
        elif d == 0 and s.startswith(pat, i):
            return i
        i += 1
    return -1


def offsets(text):
    starts = [0]
    for i, c in enumerate(text):
        if c == '\n':
            starts.append(i + 1)
    return starts


def off(starts, p):
    """offset of a REPL position in the command, or None when it lies outside it (positions of tactics that come
    from macro expansions can refer to other text)"""
    if not p or not 1 <= p.get('line', 0) <= len(starts):
        return None
    return starts[p['line'] - 1] + p['column']


def split_goals(g):
    goals, cur, in_target = [], [], False
    for ln in g.split('\n'):
        if not ln.strip():
            if cur:
                goals.append(cur)
            cur, in_target = [], False
            continue
        if not ln.startswith(' ') and in_target:
            goals.append(cur)
            cur, in_target = [], False
        cur.append(ln)
        if ln.startswith('⊢'):
            in_target = True
    if cur:
        goals.append(cur)
    return goals


def parse_goal(lines):
    """-> (case, [(names, type)], target) or raises ValueError(cause)"""
    case = None
    if lines and lines[0].startswith('case '):
        case, lines = lines[0][5:].strip(), lines[1:]
    entries = []
    for ln in lines:
        if ln.startswith(' ') and entries:
            entries[-1] += '\n' + ln
        else:
            entries.append(ln)
    if not entries or not entries[-1].startswith('⊢'):
        raise ValueError('no_target')
    target = entries[-1][1:].strip()
    hyps = []
    for e in entries[:-1]:
        mm = re.search(r' :(\s|$)', e)
        if not mm:
            raise ValueError('hyp_unparsed')
        k = mm.start()
        names, ty = e[:k].split(), e[k + 2:].strip()
        if not ty:
            raise ValueError('hyp_unparsed')
        v = depth0_find(ty, ' := ')
        if v >= 0:
            hyps.append((names, ty[:v].strip(), ty[v + 4:].strip()))
        else:
            hyps.append((names, ty, None))
    return case, hyps, target


def standalone(goal_lines, target_override=None, extra_binders='', piece=''):
    """-> (case, binders, target, universes, intro_prefix). Hypotheses become binders up to the first let-bound
    hypothesis (or, when the piece renames inaccessible hypotheses with rename_i, the first inaccessible one); from
    there on they move into the target as a telescope (forall / let) that the piece opens with 'intro'."""
    case, hyps, target = parse_goal(goal_lines)
    if target_override is not None:
        target = target_override
    blob = '\n'.join([t for _, t, _ in hyps] + [target, extra_binders])
    if '⋯' in blob:
        raise ValueError('elided_proof')
    if re.search(r'\?[A-Za-z_]', blob):
        raise ValueError('metavariable')
    allnames = [n for ns, _, _ in hyps for n in ns]
    used = set(allnames)
    ren = {}
    for n in allnames:
        if '✝' in n and n not in ren:
            base = n.split('✝')[0] or 'x'
            suf = n.split('✝')[1].translate(SUP)
            cand, k = f'{base}_n1{suf}', 0
            while cand in used or cand in ren.values():
                k += 1
                cand = f'{base}_n1{suf}_{k}'
            ren[n] = cand
    if ren:
        rx = re.compile('(?<![\\w.\'])(' + '|'.join(re.escape(n) for n in sorted(ren, key=len, reverse=True)) +
                        ')(?![⁰¹²³⁴⁵⁶⁷⁸⁹\\w\'])')
        sub = lambda s: rx.sub(lambda m: ren[m.group(1)], s)  # noqa: E731
    else:
        sub = lambda s: s  # noqa: E731
    k = len(hyps)
    for i, (ns, ty, val) in enumerate(hyps):
        if val is not None:
            k = i
            break
    if 'rename_i' in piece:
        for i, (ns, ty, val) in enumerate(hyps[:k]):
            if any('✝' in n and not n.startswith('inst') for n in ns):
                k = i
                break
    if extra_binders and k < len(hyps):
        raise ValueError('have_binders_with_telescope')
    binders = []
    for ns, ty, _ in hyps[:k]:
        ty2 = sub(ty)
        if all('✝' in n and n.startswith('inst') for n in ns):
            binders += [f'[{ty2}]'] * len(ns)
        else:
            binders.append('(' + ' '.join(ren.get(n, n) for n in ns) + ' : ' + ty2 + ')')
    if extra_binders:
        binders.append(sub(extra_binders))
    tele, intros = [], []
    for ns, ty, val in hyps[k:]:
        ty2 = sub(ty)
        for n in ns:
            nn = ren.get(n, n)
            if val is not None:
                tele.append(f'let {nn} : {ty2} := {sub(val)};')
            elif '✝' in n and n.startswith('inst'):
                tele.append(f'∀ [{ty2}],')
            else:
                tele.append(f'∀ ({nn} : {ty2}),')
            intros.append('_' if '✝' in n else nn)
    tgt = sub(target)
    if tele:
        tgt = '\n'.join(tele) + '\n' + tgt
    univ = sorted(set(re.findall(r'\bu_\d+\b', '\n'.join(binders) + '\n' + tgt)), key=lambda u: int(u[2:]))
    return case, binders, tgt, univ, ('intro ' + ' '.join(intros)) if intros else ''


def make_statement(name, binders, tgt, univ):
    u = ('.{' + ', '.join(univ) + '}') if univ else ''
    b = ('\n    ' + '\n    '.join(binders)) if binders else ''
    return f'theorem {name}{u}{b} :\n    ' + '\n    '.join(tgt.split('\n'))


def reindent(src, col):
    lines = src.split('\n')
    out = [lines[0].strip()]
    for ln in lines[1:]:
        lead = len(ln) - len(ln.lstrip(' '))
        out.append(ln[min(lead, col):].rstrip())
    while out and not out[-1].strip():
        out.pop()
    return '\n'.join(('  ' + x) if x else x for x in out)


def proof_tail(stmt, piece, kind):
    if kind == 'tactic':
        return stmt + ' := by\n' + piece
    return stmt + ' :=\n' + piece


def parse_have(t):
    """'have [name] [binders] : T := proof' -> (binders, T, proof_text) or raises ValueError(cause)"""
    m = re.match(r'(haveI|have)\s+', t)
    if not m:
        raise ValueError('not_have')
    s = t[m.end():]
    colon = -1
    d, i = 0, 0
    while i < len(s):
        c = s[i]
        if c in OPEN:
            d += 1
        elif c in CLOSE:
            d -= 1
        elif d == 0 and c == ':' and not s.startswith(':=', i):
            colon = i
            break
        elif d == 0 and s.startswith(':=', i):
            break
        elif d == 0 and c == '\n':
            break
        i += 1
    if colon < 0:
        raise ValueError('have_untyped')
    head, rest = s[:colon].strip(), s[colon + 1:]
    k = depth0_find(rest, ':=')
    if k < 0:
        raise ValueError('have_no_proof')
    ty, pf = rest[:k].strip(), rest[k + 2:]
    if re.search(r'(^|[\s(])_([\s)]|$)', ty):
        raise ValueError('have_placeholder')
    binders = ''
    toks = head.split(None, 1)
    if head.startswith(('(', '[', '{', '⦃')):
        binders = head
    elif len(toks) == 2:
        binders = toks[1]
    if binders and not binders.startswith(('(', '[', '{', '⦃')):
        raise ValueError('have_pattern')
    return binders, ty, pf


def line_start(cmd, a):
    return cmd.rfind('\n', 0, a) + 1


def indent_of(cmd, a):
    ls = line_start(cmd, a)
    ln = cmd[ls:cmd.find('\n', ls) if cmd.find('\n', ls) >= 0 else len(cmd)]
    return len(ln) - len(ln.lstrip(' '))


def block_end(cmd, a, col):
    """end of the block that starts on the line of offset a: the last line before the first later non-blank line
    indented at most col"""
    e = cmd.find('\n', a)
    if e < 0:
        return len(cmd.rstrip())
    last = e
    pos = e + 1
    while pos < len(cmd):
        nl = cmd.find('\n', pos)
        nl = len(cmd) if nl < 0 else nl
        ln = cmd[pos:nl]
        if ln.strip():
            if len(ln) - len(ln.lstrip(' ')) <= col:
                break
            last = nl
        pos = nl + 1
    return last


def candidates(cmd, tactics, parent, goals_of=None):
    """finer candidates from one parent's tactic list -> list of dicts (or skip rows). goals_of(tactic) returns the
    goals before the tactic as a list of printed goals (the REPL's tactic mode on the tactic's proof state: older
    REPL versions print the allTactics 'goals' field flat, on one line, which cannot be parsed); without it, the
    'goals' text is split."""
    st = offsets(cmd)
    tl = []
    for t in tactics:
        a, b = off(st, t.get('pos')), off(st, t.get('endPos'))
        if a is None or b is None or not 0 <= a <= b <= len(cmd):
            continue
        first = not cmd[line_start(cmd, a):a].strip()
        tl.append(dict(t, a=a, b=b, col=t['pos']['column'], first=first))
    tl.sort(key=lambda t: (t['a'], -t['b']))
    out = []
    if not tl:
        return out
    mname = re.search(r'\b(?:theorem|lemma)\s+([^\s:({\[]+)', parent['thm_stmt'])
    ns_prefix = (mname.group(1).rsplit('.', 1)[0] + '.') if mname and '.' in mname.group(1) else ''
    block_col = tl[0]['col'] if tl[0]['first'] else indent_of(cmd, tl[0]['a'])
    top, seen = [], set()
    for t in tl:
        if t['first'] and t['col'] == block_col and t['a'] not in seen:
            seen.add(t['a'])
            top.append(t)
    pend = len(cmd.rstrip())

    def add(kind, idx, tac, piece, pkind, target=None, extra=''):
        row = {'parent': parent['id'], 'kind': kind, 'index': idx}
        goal_text = tac['goals']
        gl = goals_of(tac) if goals_of else None
        gs = [g.split('\n') for g in gl] if gl is not None else split_goals(goal_text)
        if len(gs) != 1:
            row['skip'] = 'multi_goal' if gs else 'no_goal'
            out.append(row)
            return
        try:
            case, binders, tgt, univ, intro = standalone(gs[0], target, extra, piece)
        except ValueError as e:
            row['skip'] = str(e)
            if str(e) == 'no_target':
                row['goal_head'] = goal_text[:200]
            out.append(row)
            return
        if not piece.strip():
            row['skip'] = 'empty_piece'
            out.append(row)
            return
        if intro:
            if pkind == 'term':
                row['skip'] = 'term_with_telescope'
                out.append(row)
                return
            piece = '  ' + intro + '\n' + piece
        key = norm(' '.join(binders) + ' : ' + tgt)
        h = sha(parent['id'] + '|' + kind + '|' + str(idx) + '|' + key)[:12]
        name = ns_prefix + 'n1_' + h
        row.update(id=parent['id'] + '#' + kind + str(idx), name=name, statement=make_statement(name, binders, tgt, univ),
                   stmt_key_sha=sha(key), proof_kind=pkind, piece=piece, piece_sha=sha(norm(piece)), goal_case=case,
                   n_hyps=len(binders), telescope=bool(intro))
        out.append(row)

    for i, t in enumerate(top):
        if i == 0:
            continue
        if re.match(r'(case\s|next\b|[·.]\s)', cmd[t['a']:t['a'] + 6]):
            out.append({'parent': parent['id'], 'kind': 'step', 'index': i, 'skip': 'step_is_branch'})
            continue
        add('step', i, t, reindent(cmd[t['a']:pend], block_col), 'tactic')
    for j, t in enumerate(tl):
        txt = cmd[t['a']:t['a'] + 400]
        m = re.match(r'(case\s+[^=\n]*?=>|next\b[^=\n]*?=>|[·.](?=\s))', txt)
        if m:
            c0 = t['col']
            be = block_end(cmd, t['a'], c0)
            inner = [o for o in tl if t['a'] + m.end() <= o['a'] < be and o is not t]
            if inner:
                f = min(inner, key=lambda o: (o['a'], -o['b']))
                add('branch', j, f, reindent(cmd[f['a']:be], f['col'] if f['first'] else c0 + 2), 'tactic')
        if re.match(r'(have|haveI)\s', txt):
            c0 = t['col']
            be = block_end(cmd, t['a'], c0)
            try:
                binders, ty, pf = parse_have(cmd[t['a']:be])
            except ValueError as e:
                out.append({'parent': parent['id'], 'kind': 'have', 'index': j, 'skip': str(e)})
                continue
            pfs = pf.strip()
            if pfs.startswith('by'):
                inner = [o for o in tl if t['a'] < o['a'] < be and o is not t]
                if not inner:
                    out.append({'parent': parent['id'], 'kind': 'have', 'index': j, 'skip': 'have_by_no_inner'})
                    continue
                f = min(inner, key=lambda o: (o['a'], -o['b']))
                add('have', j, t, reindent(cmd[f['a']:be], f['col'] if f['first'] else c0 + 2), 'tactic',
                    target=ty, extra=binders)
            else:
                lines = pfs.split('\n')
                piece = '  ' + lines[0] + ''.join('\n    ' + ln.strip() for ln in lines[1:] if ln.strip())
                add('have', j, t, piece, 'term', target=ty, extra=binders)
    return out


def err_cause(e):
    e = e or ''
    for k in ('unknown identifier', 'unknown constant', 'type mismatch', 'unsolved goals', 'unexpected token',
              'failed to synthesize', 'application type mismatch', 'invalid field', 'function expected',
              'ambiguous', 'unknown universe', 'expected', 'failed to elaborate', 'maximum recursion',
              'deterministic) timeout', "linarith failed", 'simp made no progress', 'no goals'):
        if k in e:
            return k
    return 'other'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['extract', 'recheck'])
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--snapshots', default='')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--files', default='', help='comma-separated source files (diagnostics)')
    ap.add_argument('--items', default='')
    ap.add_argument('--no-baseline', action='store_true')
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows_path = out / 'rows.jsonl'
    done = set()
    if rows_path.exists():
        for ln in rows_path.read_text().splitlines():
            if ln.strip():
                r = json.loads(ln)
                if a.mode == 'extract' and r.get('row') == 'parent_done':
                    done.add(r['parent'])
                elif a.mode == 'recheck':
                    done.add(r['id'])
    if a.mode == 'extract':
        obs = [json.loads(x) for x in open(C1 / 'stream' / 'obligations.jsonl') if x.strip()]
        obs = [o for o in obs if o['split'] in ('wake', 'test')]
        if a.snapshots:
            keep = set(a.snapshots.split(','))
            obs = [o for o in obs if o['snapshot_id'] in keep]
        if a.files:
            fk = set(a.files.split(','))
            obs = [o for o in obs if o['file'] in fk]
        if a.limit:
            obs = obs[:a.limit]
        units = [o for o in obs if o['id'] not in done]
        total = len(obs)
    else:
        units = [json.loads(x) for x in open(a.items) if x.strip()]
        total = len(units)
        units = [u for u in units if u['id'] not in done]
    groups = {}
    for u in units:
        snap = u['snapshot_id'] if a.mode == 'extract' else u['snapshot']
        groups.setdefault((snap, u['file']), []).append(u)
    gq = queue.Queue()
    for k in sorted(groups, key=lambda k: -len(groups[k])):
        gq.put((k, groups[k]))
    lock = threading.Lock()
    fout = open(rows_path, 'a')
    stats = {'repl_starts': 0, 'timeouts': 0, 'repl_exits': 0, 'mem_waits': 0}
    mem_limit = cc.cg('memory.max') or 64 * 2 ** 30
    werr = []

    def write(row):
        with lock:
            fout.write(json.dumps(row, ensure_ascii=False) + '\n')
            fout.flush()

    def new_repl(snap):
        with lock:
            stats['repl_starts'] += 1
        return cc.Repl(snap)

    def run_group(key, us):
        snap, rel = key
        text = (C1 / 'snap' / snap / rel).read_text(errors='replace')
        for u in us:
            u['env_at'], u['in_mutual'], _ = cc.placement(text, u['prefix_len'])
        us = sorted(us, key=lambda u: (u['env_at'], u['prefix_len'], u['id']))
        while cc.rss_of_repls() > cc.MEM_GUARD * mem_limit:
            with lock:
                stats['mem_waits'] += 1
            time.sleep(10)
        st = {'repl': new_repl(snap), 'mode': 'chunk', 'env': None, 'pos': 0, 'env_err': None}

        def restart():
            st['repl'].kill()
            st['repl'] = new_repl(snap)
            st.update(mode='full', env=None, pos=0)

        def env_before(plen):
            if st['mode'] == 'chunk' and plen > st['pos']:
                chunk = text[st['pos']:plen]
                if chunk.strip():
                    cmd = {'cmd': chunk}
                    if st['env'] is not None:
                        cmd['env'] = st['env']
                    r = st['repl'].send(cmd, cc.CHUNK_TIMEOUT)
                    errs = cc.errors(r)
                    if errs and 'env' in r:
                        r2 = st['repl'].send({'cmd': text[:plen]}, cc.PREFIX_TIMEOUT)
                        if cc.errors(r2):
                            st['env'], st['env_err'] = r.get('env', st['env']), errs[0]
                        else:
                            st.update(mode='full', env=r2.get('env'), env_err=None)
                    elif errs:
                        st['env_err'] = errs[0]
                    else:
                        st['env'] = r.get('env', st['env'])
                st['pos'] = plen
            elif st['mode'] == 'full':
                r = st['repl'].send({'cmd': text[:plen]}, cc.PREFIX_TIMEOUT)
                errs = cc.errors(r)
                st['env'], st['env_err'] = r.get('env'), (errs[0] if errs else None)
            return st['env']

        def check(stmt_tail, env, timeout=CHECK_TIMEOUT):
            cmd = {'cmd': stmt_tail}
            if env is not None:
                cmd['env'] = env
            t0 = time.time()
            try:
                r = st['repl'].send(cmd, timeout)
            except cc.ReplTimeout:
                with lock:
                    stats['timeouts'] += 1
                restart()
                return 'timeout', None, timeout
            except RuntimeError:
                with lock:
                    stats['repl_exits'] += 1
                restart()
                return 'repl_crash', None, time.time() - t0
            errs = cc.errors(r)
            if errs:
                return 'fail', errs[0], time.time() - t0
            if cc.uses_sorry(r):
                return 'sorry', None, time.time() - t0
            return 'pass', None, time.time() - t0

        def baseline(stmt, env):
            tried, closed_by, left = [], None, cc.BUDGET
            for tac in cc.TACTICS:
                if left <= 0:
                    break
                res, err, dt = check(stmt + ' := by\n  ' + tac, env, left)
                left -= dt
                if res == 'pass':
                    closed_by = tac
                    break
                tried.append(tac + ('' if res == 'fail' else ':' + res))
                if res in ('timeout', 'repl_crash'):
                    env = env_before(cur['env_at'])
                    left = 0
                    break
            return {'closed_by': closed_by, 'tried': tried, 'budget_left_s': round(max(left, 0), 2)}

        cur = {}
        try:
            for u in us:
                cur['env_at'] = u['env_at']
                t0 = time.time()
                try:
                    env = env_before(u['env_at'])
                except (cc.ReplTimeout, RuntimeError) as e:
                    restart()
                    if a.mode == 'extract':
                        write({'row': 'parent_done', 'parent': u['id'], 'result': 'prefix_' + type(e).__name__})
                    else:
                        write({'id': u['id'], 'result': 'prefix_' + type(e).__name__})
                    continue
                if a.mode == 'recheck':
                    res, err, dt = check(u['statement'] + (' := by\n' if u['proof_kind'] == 'tactic' else ' :=\n')
                                         + u['piece'], env, CHECK_TIMEOUT)
                    write({'id': u['id'], 'result': res, 'error': err and err[:300], 'cause': err_cause(err) if err
                           else None, 'check_s': round(dt, 3), 'prefix_error': st['env_err']})
                    continue
                pf = u['ground_truth_proof'].strip()
                info = {'row': 'parent_done', 'parent': u['id'], 'snapshot': snap, 'split': u['split']}
                if u['in_mutual']:
                    info['result'] = 'in_mutual'
                    write(info)
                    continue
                if not re.match(r':=\s*by\b', pf):
                    info['result'] = 'term_proof'
                    write(info)
                    continue
                lead = text[u['env_at']:u['prefix_len']]
                cmd = ''.join(f'set_option {o} in\n' for o in PP) + lead + u['thm_stmt'].rstrip() + ' ' + pf
                c = {'cmd': cmd, 'allTactics': True}
                if env is not None:
                    c['env'] = env
                try:
                    r = st['repl'].send(c, EXTRACT_TIMEOUT)
                except (cc.ReplTimeout, RuntimeError) as e:
                    restart()
                    info['result'] = 'extract_' + type(e).__name__
                    write(info)
                    continue
                errs = cc.errors(r)
                info['parent_errors'] = len(errs)
                gcache = {}

                def goals_of(tac):
                    ps = tac.get('proofState')
                    if ps is None:
                        return None
                    if ps not in gcache:
                        try:
                            g = st['repl'].send({'tactic': 'skip', 'proofState': ps}, 60)
                            gcache[ps] = g.get('goals') if isinstance(g.get('goals'), list) else None
                        except (cc.ReplTimeout, RuntimeError):
                            gcache[ps] = None
                            restart()
                    return gcache[ps]
                try:
                    cands = candidates(cmd, r.get('tactics', []), u, goals_of)
                except Exception as exc:  # noqa: BLE001  (one parent's failure must not abandon its file)
                    info.update(result='candidates_error', error=f'{type(exc).__name__}: {str(exc)[:200]}')
                    write(info)
                    continue
                if st['mode'] == 'full' and st['env'] is None:
                    env = env_before(u['env_at'])
                n_pass = 0
                for cd in cands:
                    if 'skip' not in cd and time.time() - t0 > PARENT_CAP:
                        cd = {k: cd[k] for k in ('parent', 'kind', 'index')}
                        cd['skip'] = 'parent_time_cap'
                    if 'skip' in cd:
                        cd.update(row='skip', snapshot=snap, split=u['split'])
                        write(cd)
                        continue
                    tail = proof_tail(cd['statement'], cd['piece'], cd['proof_kind'])
                    res, err, dt = check(tail, env)
                    if res in ('timeout', 'repl_crash'):
                        env = env_before(u['env_at'])
                    cd.update(row='item', snapshot=snap, split=u['split'], file=rel, prefix_len=u['prefix_len'],
                              result=res, error=err and err[:300], cause=err_cause(err) if err else None,
                              check_s=round(dt, 3), window=u.get('window'), prefix_error=st['env_err'])
                    if res == 'pass':
                        n_pass += 1
                        if not a.no_baseline:
                            cd['baseline'] = baseline(cd['statement'], env)
                            env = st['env']
                    write(cd)
                info.update(result='ok', n_tactics=len(r.get('tactics', [])), n_candidates=len(cands), n_pass=n_pass,
                            elapsed_s=round(time.time() - t0, 2))
                write(info)
        finally:
            st['repl'].kill()

    def worker(wid):
        while True:
            try:
                key, us = gq.get_nowait()
            except queue.Empty:
                return
            try:
                run_group(key, us)
            except Exception as exc:  # noqa: BLE001
                with lock:
                    werr.append(f'worker {wid} {key}: {type(exc).__name__}: {str(exc)[:200]} | '
                                + traceback.format_exc()[-700:].replace('\n', ' / '))

    t0 = time.time()
    ths = [threading.Thread(target=worker, args=(i,)) for i in range(a.workers)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    fout.close()
    rows = [json.loads(x) for x in rows_path.read_text().splitlines() if x.strip()]
    if a.mode == 'extract':
        finished = {r['parent'] for r in rows if r.get('row') == 'parent_done'}
        complete = not werr and len(finished) >= total
    else:
        complete = not werr and len({r['id'] for r in rows}) >= total
    summ = {'mode': a.mode, 'units': total, 'rows': len(rows), 'wall_s': round(time.time() - t0, 1),
            'workers': a.workers, 'worker_errors': werr, 'complete': complete, **stats}
    (out / 'summary.json').write_text(json.dumps(summ, indent=1))
    print(json.dumps(summ), flush=True)
    if complete:
        (out / 'complete').touch()


if __name__ == '__main__':
    main()

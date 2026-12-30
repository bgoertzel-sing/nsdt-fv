"""D1: the redacted view of one stage's snapshot (design section 1, step 1).

Declarations are located in the source by hash, not by name: runs/C1/stream_manifest.jsonl.gz holds sha256 of every
obligation's statement and proof. A span is accepted only if both hashes match, so a wrong cut can't pass silently.

  test and benchmark theorems of the stage   removed completely (doc comment, attributes, name, statement, proof)
  every other theorem of the project         statement kept, proof replaced by sorry
  Prop instances listed in the manifest      the same as theorems
An obligation whose hashes match nowhere is looked up by qualified name (listed in `by_name`); one found neither way is in `missing`; build_view refuses unless allow_missing.
"""
import gzip
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NF = HERE.parent
for p in (str(NF.parent), str(NF / 'c2')):
    if p not in sys.path:
        sys.path.insert(0, p)
import c2_extract as X  # noqa: E402
from nsdt_fv.data.extract import find_body_start, module_files, sha256, statement_core  # noqa: E402

DECL_LINE = re.compile(r'^[ \t]*(?:/--|@\[|(?:(?:private|protected|noncomputable|nonrec|scoped|local|unsafe|partial)\s+)*'
                       r'(?:theorem|lemma|instance|def|abbrev)\b)', re.M)
HELD = ('test', 'benchmark')
SORRY = ':= by\n  sorry'
REMOVED = 'removed_theorem'
MARK = re.compile('\x00(\\d+)\x00')       # where a test theorem was cut; taken out again at the end
MIN_PROOF = 40          # design rule L-a


class ViewError(RuntimeError):
    pass


def load_manifest(path=NF / 'runs' / 'C1' / 'stream_manifest.jsonl.gz'):
    return [json.loads(l) for l in gzip.open(path, 'rt')]


def _starts(text):
    """Candidate declaration starts: the line start and the first non-blank column of each matching line."""
    out = set()
    for m in DECL_LINE.finditer(text):
        s = m.start()
        out |= {s, s + len(m.group(0)) - len(m.group(0).lstrip())}
    return sorted(out)


def _name_at(text, p):
    m = re.compile(r'\b(?:theorem|lemma|instance|def|abbrev)\b').search(text, p)
    return m.end() if m else p


def _proof_end(text, b, want):
    """End e with sha256(text[b:e].strip()) == want; e runs over line ends."""
    e = b
    while e < len(text):
        n = text.find('\n', e)
        n = len(text) if n < 0 else n
        if text[e:n].strip() and sha256(text[b:n].strip()) == want:
            return n
        if n - b > 200000:
            break
        e = n + 1
    return None


def _skip_docs(text, p):
    """Index after leading doc comments, comments and blanks, so the body search starts at the declaration."""
    while True:
        m = re.compile(r'\s*(?:/-.*?-/|--[^\n]*\n)', re.S).match(text, p)
        if not m:
            return p
        p = m.end()


def locate(text, wanted):
    """wanted: {statement_sha256: [manifest rows]} -> {row id: (start, body, end)}."""
    found = {}
    for p in _starts(text):
        b = find_body_start(text, _name_at(text, _skip_docs(text, p)))
        if b is None:
            continue
        for r in wanted.get(sha256(text[p:b].strip()), ()):
            if r['id'] in found:
                continue
            e = _proof_end(text, b, r['proof_sha256'])
            if e is not None:
                found[r['id']] = (p, b, e)
    return found


def _with_leading_docs(text, s):
    """Move the start back over a doc comment or attribute lines directly above."""
    while True:
        head = text[:s].rstrip()
        if head.endswith('-/'):
            k = head.rfind('/--')
            if k >= 0 and '-/' not in head[k:-2]:
                s = k
                continue
        ln = head.rfind('\n') + 1
        if head[ln:].lstrip().startswith('@[') and head.endswith(']'):
            s = ln
            continue
        return s


def mentions(text, name):
    """Whole-identifier occurrence of `name` in text."""
    return re.search(r"(?<![\w.'])" + re.escape(name) + r"(?![\w'])", text) is not None


def signature(stmt):
    """Binders and type without doc comment, attributes, modifiers, keyword, name and whitespace."""
    core = re.sub(r'\s*:=\s*(by)?\s*$', '', statement_core(stmt).rstrip())
    return ''.join(re.sub(r'^\s*(theorem|lemma|instance|example|def|abbrev)\b\s*(?:[^\s:({\[⦃]+)?', '', core).split())


IDENT = re.compile(r"(?<![\w'.])[^\W\d][\w'!?]*(?:\.[^\W\d][\w'!?]*)*")


def prefixes(text):
    """Every namespace a name in this file can be resolved through (all namespaces and opens of the file)."""
    out = {''}
    for d in X.parse_file(text)[1]:
        parts = d['namespace'].split('.') if d['namespace'] else []
        out |= {'.'.join(parts[:k]) for k in range(1, len(parts) + 1)} | set(d['opens'])
    for m in re.finditer(r'^\s*(?:namespace|open)\s+([^\n]*)', text, re.M):
        out |= {w for w in m.group(1).split() if w not in ('in', 'scoped', 'hiding', 'renaming')}
    return out | {f'{a}.{b}' for a in out for b in out if a and b}


def citations(text, held_names, kept_names):
    """[(start, end, held name)]: identifiers that resolve to a removed theorem and to no declaration still in view.
    A trailing projection or field (`thm.mp`) counts as a citation of `thm`."""
    last = {n.split('.')[-1] for n in held_names}
    if not any(l in text for l in last):
        return []
    pre, out = prefixes(text), []
    for m in IDENT.finditer(text):
        parts = m.group(0).split('.')
        for k in range(len(parts), 0, -1):
            if parts[k - 1] not in last:
                continue
            tok = '.'.join(parts[:k])
            full = {f'{p}.{tok}' if p else tok for p in pre}
            if full & kept_names:
                break
            hit = full & held_names
            if hit:
                out.append((m.start(), m.start() + len(tok), sorted(hit)[0]))
                break
    return out


def drop_mentions(files, texts):
    """Third pass: declarations that state the same as a removed theorem are removed too, and citations of a removed
    theorem in what is left become REMOVED. -> (same-statement removals, citations replaced)"""
    held = [t for t in texts.values() if t['split'] in HELD]
    sigs, names = {signature(t['statement']) for t in held}, {t['decl'].split('~')[0] for t in held}
    same = cited = 0
    for rel, text in files.items():
        cuts = [(_with_leading_docs(text, d['start']), d['end']) for d in X.parse_file(text, rel)[1]
                if d['kind'] in ('theorem', 'instance', 'example') and signature(d['thm_stmt']) in sigs]
        for a, z in sorted(cuts, reverse=True):
            text = text[:a] + ''.join(m.group(0) for m in MARK.finditer(text[a:z])) + text[z:]
        same += len(cuts)
        files[rel] = text
    kept = {d['name'] for rel, t in files.items() for d in X.parse_file(t, rel)[1] if d['name']} - names
    for rel, text in files.items():
        for a, z, _ in reversed(citations(text, names, kept)):
            text = text[:a] + REMOVED + text[z:]
            cited += 1
        files[rel] = text
    return same, cited


def scrub(text, proofs):
    """Second pass, by text: a stage proof (40+ characters, any whitespace) repeated elsewhere, e.g. in an `example`, an
    unnamed instance or a Prop-valued def, is replaced by sorry. -> (text, number replaced)"""
    n, flat = 0, ' '.join(text.split())
    for p in proofs:
        if p not in flat:
            continue
        rep = ':= by sorry' if p.startswith(':=') else 'sorry'
        text, k = re.subn(r'\s+'.join(re.escape(w) for w in p.split()), rep, text)
        if k:
            n += k
            flat = ' '.join(text.split())
    return text, n


def build_view(snap_dir, snapshot_id, manifest, allow_missing=False):
    """-> {'files': {rel: redacted text}, 'missing': [...], 'removed': [...], 'counts': {...}, 'spans': {...}}"""
    snap_dir = Path(snap_dir)
    rows = [m for m in manifest if m['snapshot_id'] == snapshot_id]
    if not rows:
        raise ViewError(f'no obligations for {snapshot_id}')
    order = {r['id']: k for k, r in enumerate(rows)}
    mf = {k: str(v) for k, v in module_files(snap_dir).items()}
    by_file, missing = {}, []
    for r in rows:
        rel = mf.get(r['module'])
        if rel is None:
            missing.append(r['id'])
        else:
            by_file.setdefault(rel, []).append(r)
    files, spans, removed, by_name, texts = {}, {}, [], [], {}
    counts = dict(obligations=len(rows), held_removed=0, wake_sorry=0, other_sorry=0)
    for rel in sorted(set(mf.values())):
        text = (snap_dir / rel).read_text(encoding='utf-8', errors='replace')
        want = {}
        for r in by_file.get(rel, []):
            want.setdefault(r['statement_sha256'], []).append(r)
        loc = locate(text, want)
        edits = []
        parsed = X.parse_file(text, rel)[1]
        for r in by_file.get(rel, []):
            if r['id'] not in loc:
                # the recorded statement was cut differently (e.g. by the benchmark): fall back to the qualified name;
                # every declaration of that name is treated as this obligation
                same = [d for d in parsed if d['name'] == r['decl'].split('~')[0]]
                if not same:
                    missing.append(r['id'])
                    continue
                by_name.append(r['id'])
                texts[r['id']] = dict(decl=r['decl'], split=r['split'], statement=same[0]['thm_stmt'],
                                      proof=same[0]['ground_truth_proof'] or '')
                for n_same, d in enumerate(same):
                    if r['split'] in HELD:
                        edits.append((_with_leading_docs(text, d['start']), d['end'],
                                      '' if n_same else f'\x00{order[r["id"]]}\x00'))
                    else:
                        edits.append((d['start'] + len(d['thm_stmt']), d['end'], ' ' + SORRY + '\n'))
                if r['split'] in HELD:
                    removed.append(r['id'])
                counts['held_removed' if r['split'] in HELD else 'wake_sorry'] += 1
                continue
            s, b, e = loc[r['id']]
            spans[r['id']] = (rel, s, b, e)
            texts[r['id']] = dict(decl=r['decl'], split=r['split'], statement=text[s:b], proof=text[b:e])
            if r['split'] in HELD:
                edits.append((_with_leading_docs(text, s), e, f'\x00{order[r["id"]]}\x00'))
                removed.append(r['id'])
                counts['held_removed'] += 1
            else:
                edits.append((b, e, SORRY))
                counts['wake_sorry'] += 1
        covered = [(a, z) for a, z, _ in edits]
        for d in parsed:
            if d['kind'] != 'theorem' or not d['ground_truth_proof']:
                continue
            a = d['start'] + len(d['thm_stmt'])
            if any(x < d['end'] and a < y for x, y in covered):
                continue
            edits.append((a, d['end'], ' ' + SORRY + '\n'))
            counts['other_sorry'] += 1
        out, pos = [], 0
        for a, z, rep in sorted(edits):
            if a < pos:
                out += [m.group(0) for m in MARK.finditer(rep)]
                if z > pos:            # overlapping cuts: keep removing, never restore text
                    pos = z
                continue
            out.append(text[pos:a] + rep)
            pos = z
        files[rel] = ''.join(out) + text[pos:]
    proofs = {' '.join(t['proof'].split()) for t in texts.values()}
    proofs = sorted((p for p in proofs if len(p) >= MIN_PROOF), key=lambda p: (-len(p), p))
    counts['repeated_proofs'] = 0
    for rel in files:
        files[rel], k = scrub(files[rel], proofs)
        counts['repeated_proofs'] += k
    counts['same_statement_removed'], counts['citations_replaced'] = drop_mentions(files, texts)
    positions = {}
    for rel, text in files.items():
        parts = MARK.split(text)
        files[rel], at = ''.join(parts[::2]), 0
        for k in range(1, len(parts), 2):
            at += len(parts[k - 1])
            positions[rows[int(parts[k])]['id']] = (rel, at)
    # an obligation is `absent`, not missing, if its short name occurs in no file of the finished view (its file is not
    # in this snapshot, or it is a helper inside a proof that was removed)
    ids, allv = {r['id']: r for r in rows}, '\n'.join(files.values())
    absent = [i for i in missing if not mentions(allv, re.split(r'[.~]', ids[i]['decl'].split('~')[0])[-1])]
    missing = [i for i in missing if i not in absent]
    if missing and not allow_missing:
        raise ViewError(f'{snapshot_id}: {len(missing)} obligations not located: {missing[:5]}')
    return dict(files=files, missing=missing, absent=absent, texts=texts, positions=positions, removed=removed, by_name=by_name, counts=counts, spans=spans)

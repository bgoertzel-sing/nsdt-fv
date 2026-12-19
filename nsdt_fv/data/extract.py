"""C1 (plan 8.2 C1, 5.2, 5.3 and Appendix A): obligations of the development stream from the extraction outputs.

Inputs, per window snapshot (pod side, ~/c1/out/<repo>@w<j>/, written by nsdt_fv/c1/c1_extract.py):
  FullProof/<Module>.jsonl         ntp-toolkit full_proof_training_data (srcUpToDecl, decl, proof, declName, declId)
  TacticPrediction/<Module>.jsonl  ntp-toolkit training_data (declId, state, nextTactic, ...)
  Fallback/<Module>.jsonl          the Appendix A fallback extractor (data/fallback_extract.lean): every constant of
                                   the module with kind, type, declaration range and project dependencies
The obligations of a snapshot are its source-level theorems: constants of kind theorem with a declaration range that
are not auxiliary (proof_n, match_n, _-prefixed). Their texts come from the toolkit's full_proof_training_data where
it ran (materializer 'ntp-toolkit'), else they are cut from the source by the declaration range (materializer
'fallback': the statement ends at the first top-level ':=', '|' at line start, or 'where').
Window membership follows 5.2 on the extracted declarations: a theorem is new in window j if its (qualified name,
normalised statement) key is absent from the snapshot of window j-1. Benchmark-named theorems are held out in every
window (ISSUES 63); the rest are ordered by the commit that introduced them (C1-prep's history, else git) and the last
20% are the window's test set. Held-out proofs in wake obligations' file prefixes are replaced by ':= by sorry'.
The stream is a data.stream.LeanStream (C1-prep), assembled with its lean_obligation, benchmark_obligation,
merge_stages and resolve_statement_collisions.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from .stream import (LEAN_W_STAGE_C, TEST_FRACTION, LeanStream, _live_at, benchmark_obligation, lean_obligation,
                     merge_stages, name_hash, resolve_statement_collisions)
from .schemas import validate_edge

SORRY_RE = re.compile(r"(?<![A-Za-z0-9_'.])(sorry|admit)(?![A-Za-z0-9_'])")
MODIFIERS = {"private", "protected", "noncomputable", "nonrec", "unsafe", "partial", "scoped", "local"}
OPEN = "([{⦃⟨"
CLOSE = ")]}⦄⟩"


def sha16(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", "surrogateescape")).hexdigest()[:16]


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", "surrogateescape")).hexdigest()


def norm_ws(s: str) -> str:
    return " ".join(s.split())


def _skip_block_comment(t: str, i: int) -> int:
    """t[i:] starts with '/-'; returns the index after the matching '-/' (nested)."""
    depth, i = 0, i
    while i < len(t):
        if t.startswith("/-", i):
            depth += 1
            i += 2
        elif t.startswith("-/", i):
            depth -= 1
            i += 2
            if depth == 0:
                return i
        else:
            i += 1
    return len(t)


def statement_core(stmt: str) -> str:
    """The statement from its keyword on: doc comments, comments, attributes and modifiers removed; 'lemma' read as
    'theorem'. Used for the 5.2 key (name + normalised statement)."""
    i, t = 0, stmt
    while i < len(t):
        if t[i].isspace():
            i += 1
        elif t.startswith("/-", i):
            i = _skip_block_comment(t, i)
        elif t.startswith("--", i):
            j = t.find("\n", i)
            i = len(t) if j < 0 else j + 1
        elif t.startswith("@[", i):
            d, j = 0, i + 1
            while j < len(t):
                if t[j] == "[":
                    d += 1
                elif t[j] == "]":
                    d -= 1
                    if d == 0:
                        break
                j += 1
            i = j + 1
        else:
            m = re.match(r"[A-Za-z_]+", t[i:])
            if m and m.group(0) in MODIFIERS:
                i += len(m.group(0))
                continue
            break
    core = t[i:]
    if core.startswith("lemma"):
        core = "theorem" + core[5:]
    return core


def statement_key(stmt: str) -> str:
    """5.2 key part: the statement without comments, attributes and modifiers, with all whitespace removed (a
    reformatting such as '{n: ℕ}' -> '{n : ℕ}' does not make a declaration new)."""
    return sha16("".join(statement_core(stmt).split()))


def offset_of(text: str, line: int, col: int, _cache={}) -> int:
    """Lean Position (1-based line, codepoint column) -> index into text."""
    key = id(text)
    starts = _cache.get(key)
    if starts is None or starts[0] is not text:
        st, acc = [], 0
        for ln in text.split("\n"):
            st.append(acc)
            acc += len(ln) + 1
        starts = (text, st)
        _cache.clear()
        _cache[key] = starts
    st = starts[1]
    if line - 1 >= len(st):
        return len(text)
    return min(st[line - 1] + col, len(text))


def find_body_start(t: str, i: int):
    """Index of the start of the proof/body in a declaration text t, scanning from i (the declaration's name): the
    first ':=' at bracket depth 0, a '|' that starts a line, or the keyword 'where'. Comments and strings skipped."""
    depth, n = 0, len(t)
    line_start = True
    while i < n:
        c = t[i]
        if t.startswith("--", i):
            j = t.find("\n", i)
            i = n if j < 0 else j
            continue
        if t.startswith("/-", i):
            i = _skip_block_comment(t, i)
            continue
        if c == '"':
            i += 1
            while i < n and t[i] != '"':
                i += 2 if t[i] == "\\" else 1
            i += 1
            line_start = False
            continue
        if c == "\n":
            line_start = True
            i += 1
            continue
        if c in OPEN:
            depth += 1
        elif c in CLOSE:
            depth -= 1
        elif depth == 0:
            if t.startswith(":=", i):
                return i
            if c == "|" and line_start and not t.startswith("||", i):
                return i
            if t.startswith("where", i) and (i == 0 or not (t[i - 1].isalnum() or t[i - 1] in "_.'")) and \
                    (i + 5 >= n or not (t[i + 5].isalnum() or t[i + 5] in "_'")):
                return i
        if not c.isspace():
            line_start = False
        i += 1
    return None


def _jsonl(p: Path):
    if not p.exists():
        return []
    out = []
    with open(p, errors="replace") as f:
        for ln in f:
            ln = ln.strip()
            if ln.startswith("{"):
                try:
                    out.append(json.loads(ln))
                except json.JSONDecodeError:
                    pass
    return out


def module_files(snap_dir: Path) -> dict:
    """Module name -> path of its source file (srcDir prefixes from the lakefile stripped)."""
    lf = snap_dir / "lakefile.lean"
    if not lf.exists():
        lf = snap_dir / "lakefile.toml"
    txt = lf.read_text(errors="replace") if lf.exists() else ""
    srcdirs = {s.strip("./") for s in re.findall(r'srcDir\s*:?=\s*"([^"]+)"', txt)} - {"ntp", ""}
    out = {}
    for p in sorted(snap_dir.rglob("*.lean")):
        rel = p.relative_to(snap_dir)
        if rel.parts[0] in (".lake", "ntp", "lake-packages") or rel.name.startswith("lakefile"):
            continue
        r = str(rel)[:-5]
        out[r.replace("/", ".")] = str(rel)
        for sd in srcdirs:
            if r.startswith(sd + "/"):
                out[r[len(sd) + 1:].replace("/", ".")] = str(rel)
    return out


def snapshot_constants(out_dir: Path) -> tuple:
    """(constants by module, module imports) from the fallback extractor's per-module files."""
    consts, imports = [], {}
    for p in sorted((out_dir / "Fallback").glob("*.jsonl")):
        for r in _jsonl(p):
            if r.get("rec") == "const":
                consts.append(r)
            elif r.get("rec") == "module":
                imports[r["module"]] = r["imports"]
    return consts, imports


def user_written(c: dict) -> bool:
    return c.get("range") is not None and not c.get("aux")


def dependency_graph(consts: list) -> dict:
    """name -> set of project dependencies (user-written constants only; a constructor/recursor/auxiliary dependency
    counts as its parent declaration when that is user-written). Names that occur in two modules (course repositories
    with exercise copies) are merged."""
    nodes = {c["name"] for c in consts if user_written(c)}
    g = {}
    for c in consts:
        if not user_written(c):
            continue
        ds = set()
        for d in c.get("deps_value", []) + c.get("deps_type", []):
            x = d
            while x and x not in nodes and "." in x:
                x = x.rsplit(".", 1)[0]
            if x in nodes and x != c["name"]:
                ds.add(x)
        g.setdefault(c["name"], set()).update(ds)
    return g


def depth_and_closure(g: dict) -> tuple:
    """Longest dependency chain (0 = no project dependency) and transitive dependency count, per node; cycles
    (mutual declarations) are cut at the back edge."""
    depth, clos = {}, {}
    for root in g:
        if root in depth:
            continue
        stack = [(root, iter(sorted(g.get(root, ()))))]
        on = {root}
        while stack:
            n, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                stack.pop()
                on.discard(n)
                ds = [d for d in g.get(n, ()) if d in depth]
                depth[n] = 1 + max((depth[d] for d in ds), default=-1) if g.get(n) else 0
                s = set(g.get(n, ()))
                for d in ds:
                    s |= clos[d]
                s.discard(n)
                clos[n] = s
                continue
            if nxt in depth or nxt in on or nxt not in g:
                continue
            on.add(nxt)
            stack.append((nxt, iter(sorted(g.get(nxt, ())))))
    return depth, {k: len(v) for k, v in clos.items()}


def _decl_pos(decl_id: str) -> str:
    """The toolkit's declId is <module>.<line>_<col>.<random suffix>; the suffix differs between its runs, so
    training_data and full_proof_training_data records are joined on <module>.<line>_<col>."""
    return decl_id.rsplit(".", 1)[0] if decl_id.count(".") >= 2 else decl_id


def snapshot_theorems(snap_dir: Path, out_dir: Path) -> tuple:
    """Raw theorem records of one snapshot (texts included; pod side) and extraction statistics."""
    consts, _ = snapshot_constants(out_dir)
    mfiles = module_files(snap_dir)
    fp = {}
    for p in sorted((out_dir / "FullProof").glob("*.jsonl")):
        for r in _jsonl(p):
            if r.get("declName"):
                fp.setdefault((r.get("module"), r["declName"]), r)
    states = {}
    for p in sorted((out_dir / "TacticPrediction").glob("*.jsonl")):
        for r in _jsonl(p):
            if r.get("declId") and r.get("state"):
                states.setdefault(_decl_pos(r["declId"]), []).append(r["state"])
    texts = {}
    g = dependency_graph(consts)
    depth, ntrans = depth_and_closure(g)
    stats = {"theorem_consts": 0, "user_written": 0, "toolkit": 0, "fallback": 0, "prefix_mismatch": 0,
             "unsplit": 0,  # range text without a body (generated declarations whose range is a name)
             "no_source": 0, "empty_proof": 0, "fullproof_records": len(fp)}
    out = []
    for c in consts:
        if c["kind"] != "theorem":
            continue
        stats["theorem_consts"] += 1
        if not user_written(c) or c.get("isProp") is False:
            continue
        stats["user_written"] += 1
        rel = mfiles.get(c["module"])
        if rel is None:
            stats["no_source"] += 1
            continue
        if rel not in texts:
            texts[rel] = (snap_dir / rel).read_text(errors="replace")
        text = texts[rel]
        rg = c["range"]
        start = offset_of(text, rg["line"], rg["col"])
        end = offset_of(text, rg["endLine"], rg["endCol"])
        rec = fp.get((c["module"], c["name"]))
        if rec is not None and rec.get("proof", "").strip():
            pre = rec["srcUpToDecl"]
            plen = len(pre)
            if text[:plen] != pre:
                stats["prefix_mismatch"] += 1
                plen = start
            stmt, proof, mat = rec["decl"].strip(), rec["proof"].strip(), "ntp-toolkit"
            st = states.get(_decl_pos(rec.get("declId") or ""), [])
        else:
            dt = text[start:end]
            sel = offset_of(text, rg["selLine"], rg["selCol"]) - start
            b = find_body_start(dt, max(sel, 0))
            if b is None:
                stats["unsplit"] += 1
                continue
            stmt, proof, plen, mat, st = dt[:b].rstrip(), dt[b:].strip(), start, "fallback", []
        if not proof:
            stats["empty_proof"] += 1
            continue
        stats["toolkit" if mat == "ntp-toolkit" else "fallback"] += 1
        out.append({"decl": c["name"], "module": c["module"], "file": rel, "prefix_len": plen, "decl_start": start,
                    "decl_end": end, "statement": stmt, "proof": proof, "materializer": mat,
                    "private": c.get("private", False), "deps_value": sorted(set(c.get("deps_value", [])) & set(g)),
                    "deps_type": sorted(set(c.get("deps_type", [])) & set(g)),
                    "n_deps_library": int(c.get("n_other_value", 0)) + int(c.get("n_other_type", 0)),
                    "depth": depth.get(c["name"], 0), "n_deps_transitive": ntrans.get(c["name"], 0),
                    "proof_states": st[:64], "key": [c["name"], statement_key(stmt)],
                    "has_sorry": bool(SORRY_RE.search(proof))})
    return out, stats


def definition_stats(consts: list) -> dict:
    """Channel C's reach (plan 4 C, C1): user-written definitions (kind def/opaque, not instances, not structure
    projections). has_code: the compiler produced code (not noncomputable). executable: has code and every explicit
    argument and the result is data (not a proposition, a type or a function), so the channel can generate inputs
    and compare outputs."""
    defs = [c for c in consts if c["kind"] in ("def", "opaque") and user_written(c) and not c.get("instance")
            and not c.get("projection")]
    n = len(defs)
    code = sum(1 for c in defs if c.get("has_code") and not c.get("noncomputable"))
    exe = sum(1 for c in defs if c.get("has_code") and not c.get("noncomputable") and c.get("data_sig"))
    exe_args = sum(1 for c in defs if c.get("has_code") and not c.get("noncomputable") and c.get("data_sig")
                   and c.get("has_explicit_args"))
    return {"n_defs": n, "has_code": code, "executable": exe, "executable_with_args": exe_args,
            "frac_has_code": round(code / n, 4) if n else None, "frac_executable": round(exe / n, 4) if n else None,
            "frac_executable_with_args": round(exe_args / n, 4) if n else None,
            "meta_errors": sum(1 for c in defs if c.get("meta_error"))}


# ----------------------------------------------------------------------------- entry commits
class EntryDates:
    """The commit that introduced a declaration, from C1-prep's history (runs/C1prep/history/<repo>.json.gz: name
    hash + statement hash intervals over first-parent commits); a name the scan missed is looked up with
    'git log -S' in the window's commit range (gitfn), else it gets the window's last commit."""

    def __init__(self, hist: dict, gitfn=None):
        self.h = hist
        self.by_name = {}
        for d in hist["decls"]:
            self.by_name.setdefault(d[0], []).append(d)
        self.gitfn = gitfn
        self.idx = {c[0]: i for i, c in enumerate(hist["commits"])}
        self.source = {"history": 0, "git": 0, "window_end": 0}

    def entry(self, name: str, first: int, end: int) -> tuple:
        """(commit index, source) with first <= index <= end."""
        best = None
        for d in self.by_name.get(name_hash(name), []):
            ii = _live_at(d[4], end)
            if ii >= 0:
                a = d[4][ii][0]
                best = a if best is None else max(best, a)
        if best is not None:
            self.source["history"] += 1
            return max(best, first), "history"
        if self.gitfn is not None:
            c = self.gitfn(name, self.h["commits"][first][0], self.h["commits"][end][0])
            if c in self.idx and first <= self.idx[c] <= end:
                self.source["git"] += 1
                return self.idx[c], "git"
        self.source["window_end"] += 1
        return end, "window_end"


def redact_prefix(text: str, plen: int, held: list) -> str:
    """text[:plen] with the proof of every held-out declaration in it replaced by ':= by sorry'. held: list of
    (decl_start, decl_end, proof) of held-out theorems in the same file."""
    pieces, cut = [], 0
    for s, e, proof in sorted(held):
        if e > plen or s < cut:
            continue
        k = text.find(proof, s, e)
        if k < 0:
            pieces.append(text[cut:s] + "-- (held-out declaration removed)\n")
        else:
            pieces.append(text[cut:k] + ":= by sorry")
        cut = e
    pieces.append(text[cut:plen])
    return "".join(pieces)


def redact_text(prefix: str, held: list) -> tuple:
    """Second, text-level redaction of a wake prefix: any held-out proof (of the same repository, any window) whose
    declaration's short name occurs in the prefix and whose text occurs verbatim in it is replaced by ':= by sorry'.
    Catches held-out declarations that the span redaction misses (e.g. a declaration held out in an earlier window
    whose span in this snapshot belongs to another record). held: [(short_name, proof)]. -> (text, n_replaced)"""
    n = 0
    for short, proof in held:
        if short in prefix and proof in prefix:
            rep = ":= by sorry" if proof.startswith(":=") else "sorry"
            n += prefix.count(proof)
            prefix = prefix.replace(proof, rep)
    return prefix, n


def build_extracted_stream(repos: list, snaps: dict, hists: dict, tasks: list, file_text, W: int = LEAN_W_STAGE_C,
                           test_fraction: float = TEST_FRACTION, gitfns=None, drop_wake=()) -> tuple:
    """snaps: snapshot_id -> {repo, commit, window, end_date, end_index, theorems (snapshot_theorems)};
    hists: repo -> C1-prep history; tasks: VeriSoftBench task dicts; file_text(snapshot_id, rel) -> source text.
    Returns (LeanStream, per-window details)."""
    obligations, edges, summaries, details = [], [], [], {}
    held_spans_by_sid = {}
    benchmark_found = {}
    for repo in repos:
        hist = hists[repo]
        ed = EntryDates(hist, (gitfns or {}).get(repo))
        rtasks = [t for t in tasks if t["lean_root"] == repo]
        bnames = {t["thm_name"] for t in rtasks}
        prev_keys, prev_end, held_prev = set(), -1, set()
        summ = {"repo": repo, "W": W, "windows": []}
        last_sid = None
        for j in range(1, W + 1):
            sid = f"{repo}@w{j}"
            sn = snaps[sid]
            ths = sn["theorems"]
            keys = {tuple(t["key"]) for t in ths}
            new = [t for t in ths if tuple(t["key"]) not in prev_keys]
            bench = [t for t in new if t["decl"] in bnames]
            # a theorem whose proof in the source is sorry/admit (course exercises) has no ground-truth proof (5.3):
            # it stays a declaration of the snapshot (its key counts for 5.2) but is not an obligation
            unproved = [t for t in new if t["decl"] not in bnames and t.get("has_sorry")]
            keep = [t for t in new if t["decl"] not in bnames and not t.get("has_sorry")]
            ent = {}
            for t in keep:
                ent[t["decl"], t["module"]] = ed.entry(t["decl"], prev_end + 1, sn["end_index"])
            commits = hist["commits"]
            order = sorted(keep, key=lambda t: (commits[ent[t["decl"], t["module"]][0]][1],
                                                ent[t["decl"], t["module"]][0], t["decl"], t["module"]))
            n_test = int(round(test_fraction * len(order)))
            if n_test == 0 and len(order) >= 2:
                n_test = 1
            wake, test = order[: len(order) - n_test], order[len(order) - n_test:]
            # held out for redaction: this window's test set, earlier windows' test sets (their proofs are usually
            # still in the source) and every benchmark-named declaration
            held_names = {t["decl"] for t in test} | {t["decl"] for t in ths if t["decl"] in bnames} | held_prev
            # held-out spans per file, for redaction of wake prefixes
            held_spans = {}
            for t in ths:
                if t["decl"] in held_names:
                    held_spans.setdefault(t["file"], []).append((t["decl_start"], t["decl_end"], t["proof"]))
            held_spans_by_sid[sid] = held_spans
            seen = set()
            for split, group in (("wake", wake), ("test", test)):
                for t in group:
                    text = file_text(sid, t["file"])
                    pre = text[: t["prefix_len"]]
                    if split == "wake":
                        pre = redact_prefix(text, t["prefix_len"], held_spans.get(t["file"], []))
                    name = t["decl"] if t["decl"] not in seen else f"{t['decl']}~{t['key'][1][:8]}"
                    seen.add(name)
                    e_idx, e_src = ent[t["decl"], t["module"]]
                    first_seen = commits[e_idx][1][:10]
                    td = {"decl": name, "statement": t["statement"], "proof": t["proof"], "module": t["module"],
                          "src_up_to_decl": pre, "scope": "", "deps_project": sorted(set(t["deps_value"]) |
                                                                                     set(t["deps_type"])),
                          "deps_library": [], "proof_states": t["proof_states"]}
                    o = lean_obligation(repo, sn["commit"], sid, td, j, split, first_seen, commits[e_idx][0],
                                        commits[e_idx][1], n_deps_transitive=t["n_deps_transitive"],
                                        materializer=t["materializer"])
                    o.update(n_deps_library=t["n_deps_library"], n_deps_direct=len(td["deps_project"]) +
                             t["n_deps_library"], dep_depth=t["depth"], entry_source=e_src, file=t["file"],
                             prefix_len=t["prefix_len"], decl_end=t["decl_end"], deps_proof=t["deps_value"],
                             prefix_redacted=(split == "wake"), deps_statement=t["deps_type"])
                    obligations.append(o)
                    for d in t["deps_value"]:
                        edges.append({"snapshot_id": sid, "src": name, "dst": d, "type": "proof_uses"})
                    for d in t["deps_type"]:
                        edges.append({"snapshot_id": sid, "src": name, "dst": d, "type": "statement_uses"})
            summ["windows"].append({
                "window": j, "end_commit": sn["commit"], "end_index": sn["end_index"], "end_date": sn["end_date"],
                "n_theorems_snapshot": len(ths), "n_new": len(new), "n_benchmark": len(bench),
                "n_unproved_excluded": len(unproved),
                "n_wake": len(wake), "n_test": len(test)})
            details[sid] = {"new": len(new), "bench_named": sorted(t["decl"] for t in bench),
                            # declarations held out (test) in an earlier window that are new again here because
                            # their statement changed (ISSUES 62: the new version is an obligation of this window)
                            "reentered_test_names": sum(1 for t in keep if t["decl"] in held_prev),
                            "entry_sources": {s: sum(1 for t in keep if ent[t["decl"], t["module"]][1] == s)
                                              for s in ("history", "git", "window_end")}}
            prev_keys, prev_end, last_sid = keys, sn["end_index"], sid
            held_prev |= {t["decl"] for t in test}
        summaries.append(summ)
        found = {t["decl"] for t in snaps[last_sid]["theorems"]} & bnames
        benchmark_found[repo] = {"tasks": len(rtasks), "names": len(bnames), "found_in_extraction": len(found)}
        names = [t["thm_name"] for t in rtasks]
        for t in rtasks:
            o = benchmark_obligation(t, snaps[last_sid]["commit"], last_sid, W)
            if names.count(t["thm_name"]) > 1:
                o = dict(o, decl=f"{o['decl']}~task{t['id']}", id=f"{o['id']}~task{t['id']}")
            obligations.append(o)
    stages = merge_stages(summaries)
    obligations, collisions = resolve_statement_collisions(obligations, stages)
    # a test obligation that collision resolution turned into wake (ISSUES 62) still has its raw prefix: redact it
    # by span now, like every other wake prefix
    n_late_span = 0
    for i, o in enumerate(obligations):
        if o["split"] == "wake" and not o.get("prefix_redacted", True):
            red = redact_prefix(file_text(o["snapshot_id"], o["file"]), o["prefix_len"],
                                held_spans_by_sid.get(o["snapshot_id"], {}).get(o["file"], []))
            obligations[i] = dict(o, src_up_to_decl=red, prefix_redacted=True)
            n_late_span += 1
    # text-level redaction of wake prefixes (second pass, after every window's held-out set is known)
    held_by_repo = {}
    for o in obligations:
        if o["split"] in ("test", "benchmark") and len((o.get("proof") or "").strip()) >= 24:
            held_by_repo.setdefault(o["repo"], []).append((o["decl"].split("~")[0].split(".")[-1], o["proof"].strip()))
    n_text_redacted = 0
    for i, o in enumerate(obligations):
        if o["split"] == "wake":
            red, n = redact_text(o["src_up_to_decl"], held_by_repo.get(o["repo"], []))
            if n:
                obligations[i] = dict(o, src_up_to_decl=red)
                n_text_redacted += n
    # wake obligations whose training examples the guard raised on in an earlier run (listed in the guard's report)
    drop_wake = set(drop_wake)
    n_dropped = sum(1 for o in obligations if o["split"] == "wake" and o["id"] in drop_wake)
    obligations = [o for o in obligations if not (o["split"] == "wake" and o["id"] in drop_wake)]

    kept = {(o["repo"], o["decl"]) for o in obligations}
    edges = [e for e in edges if (e["snapshot_id"].split("@")[0], e["src"]) in kept]
    for e in edges:
        validate_edge(e)
    snapshots = {sid: {k: snaps[sid][k] for k in ("repo", "commit", "window", "end_date", "end_index")}
                 for sid in snaps}
    cfg = {"W": W, "test_fraction": test_fraction, "materializer": "extraction (ntp-toolkit / fallback)",
           "repos": repos, "benchmark": benchmark_found, "collisions": collisions,
           "wake_prefix_text_redactions": n_text_redacted, "wake_dropped_by_guard": n_dropped,
           "test_to_wake_prefixes_redacted": n_late_span}
    return LeanStream(repos, obligations, edges, snapshots, stages, summaries, cfg), details

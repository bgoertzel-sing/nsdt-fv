"""N4A step 1: source-level history scan of candidate Lean 4 repositories outside VeriSoftBench's 23.

Reuses C1-prep's scanner unchanged (bench/vsb_history.py, scan version vsb_history/3: a regular-expression count of
theorem/lemma declarations at every first-parent commit). For a candidate there is no benchmark pin, so the whole
first-parent history up to the clone's HEAD is the history (c* := HEAD at scan time, no forward set).

THESE ARE ESTIMATES (source level). Nothing from the repositories' source is written: names and statements are stored
only as sha256 prefixes, exactly as C1-prep.

Per repository it writes runs/N4A/history/<name>.json.gz (C1-prep's format) and a summary row with
  - live keys at HEAD, keys ever, commits, first/last commit date, max keys entering in one commit;
  - windows of >= MIN_NEW new keys: the history cut greedily from the start into consecutive windows, each ending at the
    first commit where the keys live there and absent at the previous cut reach MIN_NEW (plan 5.2's definition of 'new');
    the tail that does not reach MIN_NEW is merged into the last window;
  - the share of HEAD-live keys whose first entry is on/after the Qwen3 release (rule L5);
  - overlap with the 23: keys (qualified-name hash, statement hash) and statement hashes shared with ANY declaration
    ever seen in C1-prep's committed histories (runs/C1prep/history/*.json.gz). The held-out repositories are not
    opened: only C1-prep's committed hashes are read.
  - dependencies: lake-manifest.json / lakefile at HEAD and at every window end, matched against the 23's names/URLs.

Usage: python -m nsdt_fv.n4a.scan --clones DIR [--out nsdt_fv/runs/N4A] [name ...]
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import gzip
import json
import os
import re
import subprocess
import sys
import time

from nsdt_fv.bench import vsb_history as vh
from nsdt_fv.data import stream as st

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
QWEN3_RELEASE = "2025-04-29T00:00:00Z"   # Qwen3 release (blog post 2025-04-29); rule L5
MIN_NEW = 300
VSB_REPOS = os.path.join(PKG, "bench", "vsb", "repos.json")
C1PREP_HIST = os.path.join(PKG, "runs", "C1prep", "history")


def load_candidates():
    out = []
    for line in open(os.path.join(HERE, "candidates.tsv")):
        if line.startswith("#") or not line.strip():
            continue
        name, url, area = line.rstrip("\n").split("\t")
        out.append({"name": name, "url": url, "area": area})
    return out


def vsb_keysets():
    """Union over the 23 of every (name_sha16, stmt_sha16) key and statement hash in C1-prep's committed histories."""
    keys, stmts, per_repo = set(), set(), {}
    for p in sorted(glob.glob(os.path.join(C1PREP_HIST, "*.json.gz"))):
        h = st.load_history(p)
        ks = {(d[0], d[1]) for d in h["decls"]}
        per_repo[h["repo"]] = ks
        keys |= ks
        stmts |= {d[1] for d in h["decls"]}
    return keys, stmts, per_repo


def vsb_dep_patterns():
    repos = json.load(open(VSB_REPOS))["repos"]
    pats = {}
    for name, v in repos.items():
        slug = v["url"].removeprefix("https://github.com/").removesuffix(".git").lower()
        pats[name] = slug
    return pats


def greedy_windows(hist: dict, min_new: int = MIN_NEW) -> list:
    """Consecutive windows from the first commit, each closing at the first commit k where the number of keys live at
    k and not live at the previous cut reaches min_new. Returns [(end_index, n_new)]; a tail below min_new is merged
    into the last window (its count recomputed)."""
    n = len(hist["commits"])
    decls = hist["decls"]
    cuts, prev = [], -1
    while True:
        not_prev = [not (prev >= 0 and st._live_at(d[4], prev) >= 0) for d in decls]
        cnt = st._counts_live(hist, not_prev)
        k = next((k for k in range(prev + 1, n) if cnt[k] >= min_new), None)
        if k is None:
            break
        cuts.append(k)
        prev = k
    if cuts and cuts[-1] != n - 1:
        tail_prev = cuts[-2] if len(cuts) > 1 else -1
        cuts[-1] = n - 1
    out, prev = [], -1
    for k in cuts:
        m = sum(1 for d in decls if st._live_at(d[4], k) >= 0 and not (prev >= 0 and st._live_at(d[4], prev) >= 0))
        out.append((k, m))
        prev = k
    return out


def deps_at(clone: str, commit: str) -> str:
    txt = ""
    for f in ("lake-manifest.json", "lakefile.lean", "lakefile.toml"):
        r = subprocess.run(["git", "-C", clone, "show", f"{commit}:{f}"], capture_output=True)
        if r.returncode == 0:
            txt += r.stdout.decode("utf-8", "replace").lower() + "\n"
    # sub-directory Lean projects (e.g. cedar-lean/, backends/lean/)
    r = subprocess.run(["git", "-C", clone, "ls-tree", "-r", "--name-only", commit], capture_output=True)
    for p in r.stdout.decode().split("\n"):
        if p.count("/") <= 2 and os.path.basename(p) in ("lake-manifest.json", "lakefile.lean", "lakefile.toml") \
                and "/" in p and ".lake/" not in p:
            r2 = subprocess.run(["git", "-C", clone, "show", f"{commit}:{p}"], capture_output=True)
            txt += r2.stdout.decode("utf-8", "replace").lower() + "\n"
    return txt


def dep_match(txt: str, name: str, slug: str) -> bool:
    """True if a manifest/lakefile text (lower-cased) names one of the 23: its GitHub owner/repo, a manifest entry
    '"name": "<name>"', or a lakefile 'require <name>' / 'require "<name>"'."""
    n = name.lower()
    return (slug in txt or f'"name": "{n}"' in txt
            or re.search(r'require\s+(?:"|«)?' + re.escape(n) + r'(?:"|»)?(?:\s|$)', txt) is not None
            or re.search(r'^\s*name\s*=\s*"' + re.escape(n) + '"', txt, re.M) is not None and "[[require]]" in txt)


def toolchains(clone: str, commit: str) -> list:
    r = subprocess.run(["git", "-C", clone, "ls-tree", "-r", "--name-only", commit], capture_output=True)
    out = []
    for p in r.stdout.decode().split("\n"):
        if os.path.basename(p) == "lean-toolchain" and p.count("/") <= 2 and ".lake/" not in p:
            r2 = subprocess.run(["git", "-C", clone, "show", f"{commit}:{p}"], capture_output=True)
            out.append((p, r2.stdout.decode().strip()))
    return out


def summarize(c: dict, hist: dict, clone: str, vkeys, vstmts, vper, pats) -> dict:
    commits, decls = hist["commits"], hist["decls"]
    n = len(commits)
    last = n - 1
    live = [d for d in decls if st._live_at(d[4], last) >= 0]
    first_entry = {id(d): commits[d[4][0][0]][1] for d in decls}
    post = sum(1 for d in live if first_entry[id(d)] >= QWEN3_RELEASE)
    wins = greedy_windows(hist)
    win_rows, prev = [], -1
    dep_hits = {}
    for k, m in wins:
        win_rows.append({"end_index": k, "first_commit": commits[prev + 1][0], "end_commit": commits[k][0],
                         "start_date": commits[prev + 1][1], "end_date": commits[k][1], "n_commits": k - prev,
                         "n_new": m})
        prev = k
    for k in sorted({w["end_index"] for w in win_rows} | {last}):
        txt = deps_at(clone, commits[k][0])
        for name, slug in pats.items():
            if dep_match(txt, name, slug):
                dep_hits.setdefault(name, []).append(commits[k][0][:10])
    ckeys = {(d[0], d[1]) for d in decls}
    cstmts = {d[1] for d in decls}
    key_overlap = {r: len(ckeys & ks) for r, ks in vper.items() if ckeys & ks}
    max_commit = max(commits, key=lambda x: x[3]) if commits else None
    return {
        "name": c["name"], "url": c["url"], "area": c["area"], "head": commits[last][0],
        "first_date": commits[0][1], "head_date": commits[last][1], "n_commits": n,
        "live_at_head": len(live), "live_testlike": sum(d[3] for d in live), "keys_ever": len(decls),
        "entries": sum(len(d[4]) for d in decls), "max_per_commit": [max_commit[3], max_commit[0][:8]] if n else None,
        "post_qwen3_live": post, "post_qwen3_share": round(post / len(live), 3) if live else None,
        "windows_ge300": win_rows, "n_windows_ge300": sum(1 for w in win_rows if w["n_new"] >= MIN_NEW),
        "toolchains_head": toolchains(clone, commits[last][0]),
        "vsb_key_overlap": key_overlap, "vsb_key_overlap_total": len(ckeys & vkeys),
        "vsb_stmt_overlap_total": len(cstmts & vstmts), "n_keys": len(ckeys),
        "vsb_dependency_hits": dep_hits,
    }


# Candidates scanned under one path prefix only (the Lean project that is built), with the reason.
PREFIX = {"aeneas": (("backends/lean/",), "only the Lean library is used; tests/ holds a Curve25519 test (plan 5.5 material)"),
          "lean-regex": (("regex/", "correctness/"), "the built project is correctness/ (requires regex/); regexvibe/ is a separate, not built project")}


def prefixed_git(prefixes):
    prefix = tuple(prefixes)
    class PrefixGit(vh.Git):
        def lean_tree(self, commit):
            return {p: s for p, s in super().lean_tree(commit).items() if p.startswith(prefix)}

        def diff(self, a, b):
            return [x for x in super().diff(a, b) if x[0].startswith(prefix)]
    return PrefixGit


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--clones", required=True)
    ap.add_argument("--out", default=os.path.join(PKG, "runs", "N4A"))
    ap.add_argument("names", nargs="*")
    a = ap.parse_args(argv)
    cands = [c for c in load_candidates() if not a.names or c["name"] in a.names]
    os.makedirs(os.path.join(a.out, "history"), exist_ok=True)
    os.makedirs(os.path.join(a.out, "scan"), exist_ok=True)
    vkeys, vstmts, vper = vsb_keysets()
    pats = vsb_dep_patterns()
    for c in cands:
        clone = os.path.join(a.clones, c["name"] + ".git")
        outp = os.path.join(a.out, "scan", c["name"] + ".json")
        if os.path.exists(outp):
            print(f"skip {c['name']}", flush=True)
            continue
        if not os.path.isdir(clone):
            print(f"{c['name']}: no clone", flush=True)
            continue
        t0 = time.time()
        head = subprocess.run(["git", "-C", clone, "rev-parse", "HEAD"], capture_output=True).stdout.decode().strip()
        info = {"commit": head, "url": c["url"], "commit_date": None}
        orig_git = vh.Git
        if c["name"] in PREFIX:
            vh.Git = prefixed_git(PREFIX[c["name"]][0])
        try:
            hist = vh.scan_repo(c["name"], info, clone)
        except Exception as e:  # noqa: BLE001 - record and continue with the next candidate
            json.dump({"name": c["name"], "error": repr(e)}, open(outp, "w"))
            print(f"{c['name']}: ERROR {e!r}", flush=True)
            continue
        finally:
            vh.Git = orig_git
        if c["name"] in PREFIX:
            hist["path_prefix"] = PREFIX[c["name"]][0]
        with gzip.GzipFile(os.path.join(a.out, "history", c["name"] + ".json.gz"), "wb", mtime=0) as f:
            f.write(json.dumps(hist, sort_keys=True, separators=(",", ":")).encode())
        s = summarize(c, hist, clone, vkeys, vstmts, vper, pats)
        s["scan_seconds"] = round(time.time() - t0, 1)
        s["scan_version"] = vh.SCAN_VERSION
        if c["name"] in PREFIX:
            s["path_prefix"], s["path_prefix_reason"] = PREFIX[c["name"]]
        json.dump(s, open(outp, "w"), indent=1, sort_keys=True)
        print(f"{c['name']}: commits {s['n_commits']} live {s['live_at_head']} windows>=300 {s['n_windows_ge300']} "
              f"post-Qwen3 {s['post_qwen3_share']} vsb key overlap {s['vsb_key_overlap_total']} "
              f"deps {s['vsb_dependency_hits']} {s['scan_seconds']}s", flush=True)


if __name__ == "__main__":
    main()

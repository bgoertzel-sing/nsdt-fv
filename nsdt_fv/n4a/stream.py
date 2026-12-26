"""N4A A5: a proposed stream over the viable candidates (source-level estimates; pop-os side, reads the bare clones,
runs nothing from them).

Stages = for each repository, its last K name-level windows of >= 300 new names (tables.name_hist + scan.greedy_windows;
a window's new names are live at its end commit and absent at the previous cut, plan 5.2 with names instead of keys).
Order = plan 5.2 (window end date, ties by repository name), then neighbours from the same repository are separated by
moving the later stage forward to the first position where it has different neighbours (logged).
Per stage: new names, estimated whole-proof obligations (new names x the extraction yield measured on the pod, wake/test
80/20 as 5.2), the share of new names first seen on/after Qwen3's release (L5), the window's dates and end commit.
Neighbour difference = 1 - Jaccard of the identifier sets of the new declarations' statements (identifiers of length
>= 3 in the statement text, Lean keywords removed); the statements are read from the clone at the window's end commit
and only the resulting numbers are written.
Usage: python -m nsdt_fv.n4a.stream --clones DIR --yields runs/N4A/yields.json [--k 2] name ...
Writes runs/N4A/stream.json and stream.md.
"""
import argparse
import json
import os
import re

from nsdt_fv.bench import vsb_history as vh
from nsdt_fv.data import stream as st
from nsdt_fv.n4a import scan, tables

OUT = os.path.join(scan.PKG, "runs", "N4A")
KW = set("""theorem lemma def fun forall exists let have show from by then else if match with at in do return where
instance class structure inductive Type Prop Sort true false and not or the for this""".split())
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_.']{2,}")


def window_stmt_tokens(g, commit, name_hashes):
    toks = set()
    for path, sha in g.lean_tree(commit).items():
        txt = g.text(sha)
        for q, stmt in vh.scan_lean(txt):
            if vh.h16(q) in name_hashes:
                toks |= {t for t in IDENT.findall(stmt) if t not in KW}
    return toks


def repo_stages(name, clones, k, yld):
    h = st.load_history(os.path.join(OUT, "history", name + ".json.gz"))
    commits = h["commits"]
    nh = tables.name_hist(h)
    wins = scan.greedy_windows(nh, scan.MIN_NEW)
    wins = [w for w in wins if w[1] >= scan.MIN_NEW][-k:]
    allw = scan.greedy_windows(nh, scan.MIN_NEW)
    g = vh.Git(os.path.join(clones, name + ".git"))
    out = []
    for k_end, n_new in wins:
        idx = [w[0] for w in allw].index(k_end)
        prev = allw[idx - 1][0] if idx > 0 else -1
        new = [d for d in nh["decls"] if st._live_at(d[4], k_end) >= 0 and not (prev >= 0 and st._live_at(d[4], prev) >= 0)]
        post = sum(1 for d in new if commits[d[4][0][0]][1] >= scan.QWEN3_RELEASE)
        toks = window_stmt_tokens(g, commits[k_end][0], {d[0] for d in new})
        est = round(n_new * yld)
        out.append({"stage": f"{name}@{commits[k_end][0][:8]}", "repo": name, "start": commits[prev + 1][1],
                    "end": commits[k_end][1], "end_commit": commits[k_end][0], "n_commits": k_end - prev,
                    "new_names": n_new, "yield": yld, "est_obligations": est, "est_wake": est - round(0.2 * est),
                    "est_test": round(0.2 * est), "post_qwen3_share": round(post / len(new), 3) if new else None,
                    "_toks": toks})
    return out


def jacc(a, b):
    return len(a & b) / len(a | b) if a | b else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clones", required=True)
    ap.add_argument("--yields", required=True)
    ap.add_argument("--k", type=int, default=2)
    ap.add_argument("names", nargs="+")
    a = ap.parse_args()
    yields = json.load(open(a.yields))
    areas = {c["name"]: c["area"] for c in scan.load_candidates()}
    stages = []
    for n in a.names:
        stages += repo_stages(n, a.clones, a.k, yields.get(n, 1.0))
    stages.sort(key=lambda s: (s["end"], s["repo"]))
    moves = []
    i = 1
    while i < len(stages):
        if stages[i]["repo"] == stages[i - 1]["repo"]:
            for j in range(i + 1, len(stages)):
                if stages[j]["repo"] != stages[i - 1]["repo"] and (j + 1 >= len(stages) or True):
                    s = stages.pop(j)
                    stages.insert(i, s)
                    moves.append(f"{s['stage']} moved before {stages[i + 1]['stage']}")
                    break
        i += 1
    for i, s in enumerate(stages):
        s["t"] = i + 1
        s["area"] = areas.get(s["repo"], "")
        s["diff_prev"] = round(1 - jacc(s["_toks"], stages[i - 1]["_toks"]), 3) if i else None
    same_repo = [round(1 - jacc(x["_toks"], y["_toks"]), 3) for x in stages for y in stages
                 if x["repo"] == y["repo"] and x["t"] < y["t"]]
    for s in stages:
        s["n_tokens"] = len(s.pop("_toks"))
    tot = sum(s["est_obligations"] for s in stages)
    post = sum(s["post_qwen3_share"] * s["new_names"] for s in stages) / sum(s["new_names"] for s in stages)
    js = {"k": a.k, "repos": a.names, "stages": stages, "moves": moves, "T": len(stages), "est_obligations_total": tot,
          "post_qwen3_share_weighted": round(post, 3),
          "neighbour_difference_mean": round(sum(s["diff_prev"] for s in stages[1:]) / max(1, len(stages) - 1), 3),
          "same_repo_pair_difference_mean": round(sum(same_repo) / len(same_repo), 3) if same_repo else None}
    json.dump(js, open(os.path.join(OUT, "stream.json"), "w"), indent=1)
    L = ["# N4A proposed stream (source-level estimates; generated by nsdt_fv.n4a.stream)", "",
         f"T = {len(stages)} stages from {len(a.names)} repositories, the last {a.k} windows of >= 300 new names of each; "
         f"order by window end date (5.2), same-repository neighbours separated ({len(moves)} moves). Estimated whole-proof "
         f"obligations {tot}; share of new names first seen after Qwen3's release (L5) {js['post_qwen3_share_weighted']}. "
         f"Neighbour difference (1 - Jaccard of statement identifiers) mean {js['neighbour_difference_mean']}; between two "
         f"windows of the same repository {js['same_repo_pair_difference_mean']}.", "",
         "| t | stage | area | dates | commits | new names | est. obligations (wake/test) | post-Qwen3 | difference to t-1 |",
         "|---|---|---|---|---|---|---|---|---|"]
    for s in stages:
        L.append(f"| {s['t']} | {s['stage']} | {s['area']} | {s['start'][:10]}..{s['end'][:10]} | {s['n_commits']} | "
                 f"{s['new_names']} | {s['est_obligations']} ({s['est_wake']}/{s['est_test']}) | {s['post_qwen3_share']} | "
                 f"{'' if s['diff_prev'] is None else s['diff_prev']} |")
    if moves:
        L += ["", "Moves: " + "; ".join(moves)]
    open(os.path.join(OUT, "stream.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()

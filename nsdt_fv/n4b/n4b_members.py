"""N4B (order t-2026-12-26-nsdt-fv-n4b-pilot): the pilot's window members and their wake/test split, from N4A's committed
histories only (no repository text). For each pilot repository, the last name-level window of >= 300 new names (N4A's
rule: tables.name_hist + scan.greedy_windows, N_PLAN 7 item 3) is taken; its members are the names live at the window's
end commit and not live at the previous cut; the split is plan 5.2's (data.stream.split_window: members ordered by
entry commit date, the last 20% are test). Also lists the step-A shared keys (vsb_key_overlap) of each repository.
Usage: python -m nsdt_fv.n4b.n4b_members  -> runs/N4B/members/<repo>.json
"""
from __future__ import annotations

import json
import os

from nsdt_fv.data import stream as st
from nsdt_fv.n4a import scan, tables

PKG = scan.PKG
OUT = os.path.join(PKG, "runs", "N4B", "members")
PILOT = {"lean4lean": "d0d21c1f", "FLT": "86225c8a"}


def members(repo: str) -> dict:
    h = st.load_history(os.path.join(PKG, "runs", "N4A", "history", repo + ".json.gz"))
    nh = tables.name_hist(h)
    wins = scan.greedy_windows(nh, scan.MIN_NEW)
    cuts = [k for k, _ in wins]
    k_end, n_new = wins[-1]
    assert n_new >= scan.MIN_NEW, (repo, n_new)
    commits = nh["commits"]
    assert commits[k_end][0].startswith(PILOT[repo]), (repo, commits[k_end][0])
    mem = st.window_members(nh, cuts)[-1]
    wake, test = st.split_window(nh, mem)
    sc = json.load(open(os.path.join(PKG, "runs", "N4A", "scan", repo + ".json")))
    rows = []
    for split, part in (("wake", wake), ("test", test)):
        for i, c in part:
            rows.append({"name_sha16": nh["decls"][i][0], "entry_commit": commits[c][0], "entry_date": commits[c][1],
                         "split": split})
    prev = cuts[-2] if len(cuts) > 1 else -1
    return {"repo": repo, "end_commit": commits[k_end][0], "end_date": commits[k_end][1],
            "first_commit": commits[prev + 1][0], "start_date": commits[prev + 1][1], "n_commits": k_end - prev,
            "n_new": len(mem), "n_wake": len(wake), "n_test": len(test),
            "step_a_shared_keys": sc.get("vsb_key_overlap", {}), "step_a_shared_keys_total": sc.get("vsb_key_overlap_total"),
            "step_a_shared_statements_total": sc.get("vsb_stmt_overlap_total"), "members": rows}


def main():
    os.makedirs(OUT, exist_ok=True)
    for r in PILOT:
        m = members(r)
        with open(os.path.join(OUT, r + ".json"), "w") as f:
            json.dump(m, f, indent=1)
        print(r, {k: v for k, v in m.items() if k != "members"})


if __name__ == "__main__":
    main()


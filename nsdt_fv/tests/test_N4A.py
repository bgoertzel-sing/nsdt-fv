"""N4A tests: the window cutter, the dependency matcher and the name-level merge, on synthetic histories (no network,
no clone, no Lean)."""
from nsdt_fv.n4a import scan, tables


def hist(intervals, n_commits):
    commits = [[f"c{i:02d}", f"2026-01-{i + 1:02d}T00:00:00Z", 1, 0, 0, 0, 0] for i in range(n_commits)]
    decls = [[f"n{i}", f"s{i}", "p", 0, iv] for i, iv in enumerate(intervals)]
    return {"repo": "toy", "commits": commits, "decls": decls, "n_history_commits": n_commits, "n_forward_commits": 0}


def test_greedy_windows_cuts_at_min_new():
    # 3 declarations enter at commit 0, 3 at commit 2, 1 at commit 4 (7 commits)
    iv = [[[0, None]]] * 3 + [[[2, None]]] * 3 + [[[4, None]]]
    h = hist(iv, 7)
    w = scan.greedy_windows(h, min_new=3)
    assert [k for k, _ in w] == [0, 6]          # second window absorbs the tail below 3
    assert [m for _, m in w] == [3, 4]


def test_greedy_windows_counts_new_relative_to_previous_cut():
    # d0 is deleted after the first cut and is not counted again; the last cut moves to HEAD (tail merged)
    iv = [[[0, 1]], [[0, None]], [[2, None]], [[3, None]]]
    h = hist(iv, 5)
    assert scan.greedy_windows(h, min_new=2) == [(0, 2), (4, 2)]


def test_dep_match():
    assert scan.dep_match('[[require]]\nname = "clean"\nscope = "x"', "clean", "verified-zkevm/clean")
    assert scan.dep_match('require "ArkLib" from git'.lower(), "ArkLib", "verified-zkevm/arklib")
    assert scan.dep_match('"url": "https://github.com/verified-zkevm/vcv-io"', "VCV-io", "verified-zkevm/vcv-io")
    assert not scan.dep_match('require mathlib from git "https://github.com/leanprover-community/mathlib4"',
                              "clean", "verified-zkevm/clean")
    assert not scan.dep_match('"name": "cleanup"', "clean", "verified-zkevm/clean")


def test_name_hist_merges_statement_changes():
    # same name, statement edited at commit 2: two keys, one name live throughout
    h = hist([[[0, 2]], [[2, None]]], 4)
    for d in h["decls"]:
        d[0] = "same"
    nh = tables.name_hist(h)
    assert len(nh["decls"]) == 1 and nh["decls"][0][4] == [[0, None]]
    assert scan.greedy_windows(nh, min_new=1) == [(3, 1)]

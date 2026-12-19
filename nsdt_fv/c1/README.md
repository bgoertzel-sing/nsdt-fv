# C1 on the JupyterHub pod (plan 8.2 C1, 5.2; test T7)

Pod-side scripts of C1 (order t-2026-12-19-nsdt-fv-c1). Everything runs under `/home/jovyan/c1` on the pod; the
repository receives ids, hashes, counts and times (`nsdt_fv/runs/C1/`). The pop-os side reuses C0's `jhssh.sh`,
`podup.sh`, `podwatch.sh` and `keepalive.sh` (`nsdt_fv/c0/`).

| script | what it does |
|---|---|
| `snapshots.tsv` | the eight window snapshots: C1-prep's W=2 window end commits (`runs/C1prep/windows.json`) |
| `c1_build.sh` | builds a snapshot. w2 = c*: VeriSoftBench `scripts/build_repo.sh --clone` (benchmark overlay). w1: git worktree at the window's last commit, `prefetch_revs.py`, `lake exe cache get`, `lake build`. A documented per-snapshot fix runs first if `patch.<snap>.sh` exists. Rows in `build_times.csv` |
| `patch.iris-lean@w1.sh` | the only build fix: `lean_lib iris` -> `lean_lib Iris` (case of the root file) |
| `c1_toolkit.sh` | compiles ntp-toolkit (cmu-l3/ntp-toolkit) inside the snapshot's workspace, trying toolkit commits chosen by toolchain per mode; outcomes in `toolkit_builds.csv` |
| `c1_extract.py` | builds every source module of the snapshot, runs each toolkit mode per module (`lake env <binary> <Module>`) and the Appendix A fallback extractor (`nsdt_fv/data/fallback_extract.lean`) per module; per-module rows and times |
| `c1_queue.sh` | for each snapshot: wait for its build, toolkit, extraction; resumable from done markers |
| `c1_repl_setup.sh` | leanprover-community/repl for the w1 toolchains (C0's REPLs serve w2) |
| `c1_check.py` | the fast checker extended to stream obligations: baseline tactic list and T7, file prefixes elaborated chunk by chunk in one REPL per file (C0's attribute/comment peel and mutual-block rule from `c0/c0_split.py`) |
| `c1_fallback_rerun.sh` | reran the fallback extractor on the snapshots extracted before its last fix (all eight now use one version) |
| `patch.clean@w2.sh`, `c1_redo_clean_w2.sh` | the benchmark's Equality.lean rewrite for clean@w2, and the rebuild and re-extraction of that snapshot with it |
| `c1_final.sh` | stream -> guard (-> stream without the wake obligations the guard listed -> guard) -> baseline -> T7 -> card -> collect |
| `c1_collect.py` | copies what the repository keeps into `~/c1/commit` and writes `pod_outputs.sha256` |

The Python side that turns the extraction into the stream, runs the guard and writes the data card is
`nsdt_fv/data/extract.py` and `nsdt_fv/eval/c1.py` (run on the pod from a copy of the package in `~/c1/code`).

Credit: ntp-toolkit (cmu-l3/ntp-toolkit, Apache-2.0; Hu, Zhu, Welleck, miniCTX, arXiv:2408.03350; a fork of Kim
Morrison's lean-training-data) for the extraction modes; VeriSoftBench (utopia-group/VeriSoftBench @ 8f5e8b36, MIT) for
the build script, build overlays, task file and history; leanprover-community/repl (Apache-2.0); Lean 4, Lake, elan,
Mathlib, Batteries (Apache-2.0); the four development repositories (clean MIT, iris-lean Apache-2.0,
lean-formal-reasoning-program MIT, capless-lean MIT), whose source stays on the pod.

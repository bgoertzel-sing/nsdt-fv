# N2: lean-mlir preparation for N3 (order t-2026-12-23-nsdt-fv-n2-g1-retry, Do item 4; docs/N_PLAN.md 4 and 5.2)

CPU only, on the hub pod under /home/jovyan/n2/lm, run beside N2's GPU queue and proof checks (nice -n 19, 4 CPUs by
taskset, LEAN_NUM_THREADS=4 so Lake runs at most 4 Lean jobs, a memory guard). Budget: 8 CPU-hours to build and
extract lean-mlir@w1 and @w2; otherwise N3 runs the T = 8 fallback (N_PLAN 4). The repository receives ids, hashes,
counts and times only (nsdt_fv/runs/N2/leanmlir/).

| file | side | what |
|---|---|---|
| lm_queue.sh | pod | phase 1 driver: clone, build (lm_build.sh), ntp-toolkit (C1's c1_toolkit.sh, unchanged), pilots, extraction (lm_extract.py) |
| lm_build.sh | pod | copy of c1/c1_build.sh; skips 'lake exe cache get' for snapshots whose Mathlib rev has no cache files (LM_NO_CACHE) |
| lm_extract.py | pod | copy of c1/c1_extract.py; per-module build retry only for still-unbuilt modules; optional LM_MODES |
| lm_pilot.py | pod | new: seeded pilot of C1's build_all step (24 unbuilt source modules), CPU projection |
| lm_xpilot.py | pod | new: seeded pilot of the extraction (12 built modules, every mode and the fallback), CPU projection |
| lm_measure.sh | pod | new: a timed 'lake build' (no cache step) with its CPU, used to measure the Mathlib-from-source build rate |
| lm_closure.py | pod | new: import closure of a root module over the snapshot and its packages, built/unbuilt counts |
| lm_post.sh | pod | phase 2 driver: stream, guard, baseline (test obligations), N1 finer extraction, lm_collect, lm_sets, canary |
| lm_repl_setup.sh | pod | copy of c1/c1_repl_setup.sh: local clone of the repl source, tag list for the w1 toolchain |
| lm_collect.py | pod | copy of n1/n1_collect.py: C3's pool/U1 rules computed in place, held-out side includes the other four repositories |
| lm_sets.py | pod | new: N3 lean-mlir sets (600 train / 150 non-trivial test per stage, seed 0), canary, freeze |
| lm_step.py | pod | new: runs one step under nice/taskset, CPU (RUSAGE_CHILDREN) and wall per step in cpu_steps.csv |
| lm_guard.py | pod | new: SIGSTOP/SIGCONT of the queue's process tree on memory.current 44/36 GiB or a pause file; CPU of the tree every 30 s; stops the queue at 8 build CPU-hours |
| lm_fetch.sh | pop-os | copies the kept outputs to runs/N2/leanmlir/pod with their pod-side sha256 (pod_outputs.sha256) |

C1's scripts used unchanged from ~/c1/bin (sha256 identical to nsdt_fv/c1/): c1_toolkit.sh, c1_check.py,
fallback_extract.lean (= data/fallback_extract.lean); N1's n1_finer.py unchanged (= nsdt_fv/n1/n1_finer.py).

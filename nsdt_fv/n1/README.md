# N1: finer-grained obligations, sizes and the N2/N3 plan (order t-2026-12-23-nsdt-fv-n1-plan-extract)

No training and no GPU. Pod-side scripts run under /home/jovyan/n1 on the hub pod; pop-os-side scripts run from the
repository root.

| file | side | what |
|---|---|---|
| n1_finer.py | pod | extraction of the finer obligations (have / branch / step) from the wake and test proofs of the C1 stream, standalone statements, provability check in the snapshot, baseline tactic tag; 'recheck' mode for the seeded sample |
| n1_collect.py | pod | manifest (ids, hashes, results; no text), counts, rule L1 guard with injected leaks, seeded-200 sample, recheck summary |
| n1_queue.sh | pod | resumable queue: extract, manifest, recheck, summary (done markers in ~/n1/done) |
| n1_c3_items.py | pod | C3's per-obligation sample outcomes (ids and pass bits) for the simulations |
| n1_sets.py | pop-os | N2/N3 item sets (ids per stage, sha256) from the manifest |
| n1_sizes.py | pop-os | size simulations for N2 (G1) and N3 (F), fixed seed 20261223, plus the GPU-hour model from C3's times |
| n1_tables.py | pop-os | tables of reports/N1.md and docs/N_PLAN.md (runs/N1/tables.md, gpu_hours.json) |

Reproduce (pod): `bash ~/n1/bin/n1_queue.sh` with C1's snapshots, REPLs and stream in ~/c1 and C3's prep in ~/c3.
Reproduce (pop-os, from the repository root): `python3 nsdt_fv/n1/n1_sets.py && python3 nsdt_fv/n1/n1_sizes.py --seed
20261223 --reps 2000 && python3 nsdt_fv/n1/n1_tables.py`. Outputs: nsdt_fv/runs/N1 (SHA256SUMS there).

Credits: the Lean 4 REPL (leanprover-community/repl) and C1's checker machinery (c1/c1_check.py, which builds on C0's
fast checker and split rules); the four development repositories (capless-lean, lean-formal-reasoning-program,
iris-lean, clean; licences in C1's data card) through VeriSoftBench (MIT); C3's outcomes and unit times
(runs/C3); C1-prep's source scan for the lean-mlir estimates (runs/C1prep). numpy for the simulations.

# N4C: does Qwen3-8B learn enough per new stage? (nsdt-fv N4 step C, 8B pilot on a rented GPU)

Order t-2026-12-26-nsdt-fv-n4c-pilot-8b. Branch hive/t-2026-12-26-nsdt-fv-n4c-pilot-8b; plan amendment docs/N_PLAN.md section 7b committed as ab59ddf before any 8B training or generation.

## Summary

The pilot repeated N4B with Qwen3-8B instead of Qwen3-1.7B, on one rented A100 80GB, with everything else fixed as in N_PLAN 7a. The question was whether an 8B model learns about 10 points of pass@4 from a new repository stage it did not already have just before it, where 1.7B learned 1.3. It does not. The second stage of each order added +0.3 points on FLT and +1.2 on lean4lean, with a mean of **+0.8 points (95% interval -1.3 to +3.1)**. The interval lies entirely below 10, so the reading fixed beforehand is **"too little"**. 8B minus 1.7B on this figure is -0.6 [-3.2, +2.1] (secondary, paired by item): the larger model does not learn more per stage here. It starts higher (frozen base 8.1 vs 0.0 on lean4lean, 6.2 vs 2.3 on FLT), but as with 1.7B most of what one stage gives already arrives from training on the other repository: lean4lean rose from 8.1 to 17.3 after FLT-only training, which is 0.88 of its own-stage gain. On FLT the 8B model gained almost nothing from any training (own stage +1.5 [-1.2, +4.8]).

All 9 units ran (4 training, 5 rows; every row 1,240 samples, 8 per item, none missing) and all were checked on Ilya's pod. 14 samples (all lean4lean, mostly one item) were never judged by the checker and count as failures; counted as solved instead, the mean would be -0.7 [-3.4, +2.1], so the reading cannot change. The pod was used 4.36 hours from first login to last GPU use (12-hour limit). The hand-back ("GPU work done, everything copied, please delete the pod") was ready at about 02:30Z on 2026-12-27 but could not be posted: pop-os's Tailscale key had expired at 02:17:48Z, which cut pop-os off from the hive until 2026-12-28. So the pod idled until its auto-stop at 10:26:15Z. **Final cost, read from Runpod: USD 28.28, a little over the ~USD 25 limit**: about USD 9.6 up to the last GPU use, about USD 17.7 idle until the auto-stop, the rest disk and small items. andy had the pod and its volume terminated at about 19:50Z on 2026-12-27; nothing is running or billing. All outputs were off the pod before that: I copied them to pop-os with checksums between 02:22Z and 02:25:48Z while the pod was running; andy's host session later made a second copy to vm3 after the pod had stopped. The only copies are now on vm3 (/root/backups/nsdt-fv-n4c-8b/n4c), pop-os (artifacts/N4C/final) and Ilya's pod (~/n4c/run); none of them may be deleted. A full 8B stream would cost about 61.5 GPU-hours (USD 135) and, at the measured gain, would detect total forgetting with power 0.36. That run is not a go by the reading rule; andy needs to decide what comes next.

## Self-check (order: A1-A9, U1-U3)

- **A1 done.** 7b committed as ab59ddf at 2026-12-26 21:11:44Z, before the first 8B unit (22:10:14Z, runs/N4C/pod/unit_times.json); `git diff --stat ab59ddf be7a17c -- nsdt_fv/n4c docs nsdt_fv/tests` prints nothing (the run and the first result). After review 1, two reporting-only changes were made, after all outcomes were in: nsdt_fv/n4c/n4c_report.py now also puts four of N4B's tables beside the 1.7B figure (7b item 7 already asked for them) and refuses a price-source text naming the pod; tests/test_N4C.py gained two tests for that. After review 2, n4c_report.py also gives the 8B minus 1.7B differences in three of those tables (distinct-candidate share, no-theorem share, trivial stratum) a paired 95% interval; in compare.json and compare_tables*.md only that column changed (every other entry is identical to 99c9660), and tests/test_N4C.py checks the intervals. Nothing that decides items, settings, the main figure or the reading changed; report.json, report_strict.json and unchecked.json came out byte-identical. Config diff against N4B: tests/test_N4C.py::test_unit_configs_differ_only_in_model_paths_batch and ::test_queue_settings_identical_to_n4b pass (only model, paths, lib_dir differ; no batch fallback used).
- **A2 done.** "Main figure" table: FLT +0.3 [-3.0, +3.9], lean4lean +1.2 [-1.3, +4.4], mean +0.8 [-1.3, +3.1]; reading "too little" (runs/N4C/report.json, report_strict.json).
- **A3 done.** Accuracy matrix, own stage, first stage gain, first stage after the second, transfer, and (since review 1) the distinct-candidate and no-theorem shares, the main figure without the strict-rule gate failures and the trivial stratum, each beside 1.7B in runs/N4C/compare.json, compare_tables.md, compare_tables_strict.md and in this report ("Other figures"); every 8B minus 1.7B difference is paired by item (same items, one bootstrap draw for both models) and has a 95% percentile interval, marked secondary; since review 2 this includes the distinct-candidate and no-theorem shares (draw over all items within stage, seed 20261228) and the trivial stratum (draw over its 7 items, seed 20261229), and the comparative sentences under "Other figures" are stated with those intervals. The 1.7B side of every table is asserted equal to runs/N4B/report*.json by n4c_report.py and by tests/test_N4C.py::test_other_figures_beside_1_7b.
- **A4 done.** "Transfer before own training" table: lean4lean 0.88 [0.54, 1.19] of its own-stage gain already after FLT only; FLT share not defined (own-stage gain not above 0).
- **A5 done.** Every row 1,240 samples (155 prompts x 8, missing=0 in each unit log); 14 unchecked samples listed (runs/N4C/unchecked.json), counted as failures, upper bound -0.7 [-3.4, +2.1], reading unchanged.
- **A6 done.** "Pod log": first login 21:59:00Z, each unit's minutes (start/end in runs/N4C/pod/unit_times.json), last GPU use 02:20:19Z, idle times, 4.36 h against 12, cost: final USD 28.28 from Runpod (about 9.6 to last GPU use, about 17.7 idle to auto-stop, rest disk and small items), terminated about 19:50Z 2026-12-27.
- **A7 done.** "Cost" table: full 8B stream 61.5 GPU-h (USD 134.69), without raft-lean-squad and EquiVM 41.4 GPU-h (USD 90.67), from measured rates; detection table (power 0.36 for total forgetting at the measured gain).
- **A8 done.** Results recomputed from the committed per-sample outcomes in a clean worktree of this commit (`python3 -m nsdt_fv.n4c.n4c_report --price 2.19 ...`, outputs identical, see the result report); `sha256sum -c runs/N4C/SHA256SUMS` OK; full test suite `python3 -m pytest -q` passes.
- **A9 done.** artifacts/N4C/final.sha256 (101 files: 5 rows of samples, 4 adapters, logs) checked rc 0 on pop-os and on the rented pod by 02:25:48Z on 2026-12-27; no "done" was posted before 2026-12-28 (hive unreachable). Second copy on vm3 (andy's host session) passes the same 101 checksums.
- **U1 not hit.** Items, settings and the reading rule are fixed in ab59ddf (before any 8B outcome); docs is unchanged since, and the only later code changes are the reporting additions of reviews 1 and 2 (A1 row), which leave the main figure, its reading and every N4B-code output byte-identical.
- **U2 not hit.** The result is worded "too little" by the 7a rule; the full stream is stated as not a go and left to andy.
- **U3 partly hit, stated plainly.** The pod did sit idle 8.1 h (02:20Z to the 10:26Z auto-stop) without andy being told by me: the hand-back was ready at about 02:30Z, but pop-os's Tailscale key had expired at 02:17:48Z, so no hive post got through (144 tries logged in artifacts/N4C/block_retry.log). The auto-stop bounded the idle time; andy then had the pod terminated. This is reported, not hidden.

## Self-check (N_PLAN 7b)

- **Amendment before any 8B output.** 7b committed as ab59ddf (2026-12-26 21:1xZ, after the 1.7B dry run, before the rented pod existed: pod created 21:56:21Z, first login 21:59:00Z, first 8B unit 22:10:14Z per runs/N4C/pod/unit_times.json and queue.driver.log). This report's commit adds only collected outputs, the report and runs/N4C files; no code under nsdt_fv/n4c changed after ab59ddf except where stated below (none).
- **What stays as 7a.** Unit configs (runs/N4C/pod/gen_cfg) differ from N4B's only in model, paths and lib_dir; no training unit needed the batch 1 x 16 fallback (tests/test_N4C.py passes, runs/N4C/pytest.log). Items, sets and order are N4B's (sets_public.json identical by checksum, prep_files.sha256).
- **Run order and completeness.** Order 1 (train lean4lean, r1, train FLT, r2), order 2 (train FLT, r1, train lean4lean, r2), base last; all 9 units rc 0; each row missing=0 of 155 prompts, 1,240 samples per row; 6,200 outcomes collected, guard passes (n4c_collect_pod.py).
- **Checks.** Ilya's pod check loop (N4B's checker, unchanged) checked all 5 rows: 1048, 1037, 1024, 1042, 1021 jobs; all done 2026-12-27T02:22:45Z (runs/N4C/pod/checkloop.driver.log). 14 unchecked samples, bounded below.
- **Main figure and reading.** FLT +0.3 [-3.0, +3.9], lean4lean +1.2 [-1.3, +4.4], mean +0.8 [-1.3, +3.1]: **too little** (runs/N4C/report.json; strict rule identical, report_strict.json).
- **Beside the main figure, 8B minus 1.7B, transfer, cost.** runs/N4C/compare.json, compare_tables.md, compare_tables_strict.md (n4c_report.py; the 1.7B values are recomputed from runs/N4B/pod and checked against runs/N4B/report.json).
- **12-hour rule.** 4.36 h from first login to last GPU use; the projection after the first training unit and row (about 5 h) never approached 12 h; queue.stop was never written.
- **Copy-off and hand-back (acceptance item 9: what was off the pod, when, by whom).** Final copy of run/ and logs (minus the merged model weights, which are regenerable from base + adapter) to pop-os artifacts/N4C/final: 101 files, 4,192,959,022 bytes; sha256 list checked on pop-os and on the rented pod (02:25:48Z); the 15 generation files on Ilya's pod match the same list. 4 adapters copied. Second copy (not by me): andy's host session copied /workspace/n4c to vm3:/root/backups/nsdt-fv-n4c-8b/n4c (4.0 GB) after the pod had stopped (auto-stop 10:26:15Z; the pod was stopped again after that copy and terminated by andy at about 19:50Z on 2026-12-27; the vm3 copy was checked against final.sha256 again just before); per the chief of staff, sha256sum -c passes there for all 101 files of final.sha256 and all 11 of SHA256SUMS. My pop-os copy re-checked 2026-12-28 ~12:30Z: 101 of 101 OK against final.sha256 (sha256 9c68ebf5...), and the bundle's 11 of 11 OK. The hive block "8B pilot: GPU work done, everything copied, please delete the pod" could not be posted in time (see "Pod log"). 7b item 5 named the Work group; andy's answer-1 replaced that with the hive block only, so nothing was posted in a chat.

## Results (Qwen3-8B; points of unbiased pass@4 from 8 samples, gate items lean4lean 69, FLT 78; 95% percentile bootstrap over items within stage, 10,000 resamples, seed 20261226)

### Main figure: gain of the second stage over the row just before it

| repository | 8B | 1.7B (N4B) | 8B minus 1.7B (secondary) |
|---|---|---|---|
| FLT (order 1: after lean4lean -> after FLT) | +0.3 [-3.0, +3.9] | +1.3 [-1.3, +3.9] | -1.0 [-4.2, +2.6] |
| lean4lean (order 2: after FLT -> after lean4lean) | +1.2 [-1.3, +4.4] | +1.3 [-0.3, +3.6] | -0.1 [-4.2, +3.9] |
| mean | +0.8 [-1.3, +3.1] | +1.3 [-0.2, +3.0] | -0.6 [-3.2, +2.1] |

Reading (N_PLAN 7a, unchanged in 7b): **too little**.

### Accuracy matrix, 8B (pass@4 / pass@8)

| row | lean4lean | FLT |
|---|---|---|
| frozen base | 8.1 / 11.6 | 6.2 / 7.7 |
| order 1 after lean4lean | 15.2 / 15.9 | 7.4 / 7.7 |
| order 1 after lean4lean, FLT | 17.1 / 17.4 | 7.7 / 7.7 |
| order 2 after FLT | 17.3 / 17.4 | 7.7 / 7.7 |
| order 2 after FLT, lean4lean | 18.5 / 20.3 | 8.3 / 9.0 |

The 1.7B matrix and every paired difference are in runs/N4C/compare_tables.md.

### Own stage against the frozen base (pass@4)

| stage | 8B | 1.7B | 8B minus 1.7B |
|---|---|---|---|
| order 1 lean4lean (r1) | +7.1 [+0.9, +13.8] | +12.1 [+5.1, +20.0] | -5.0 [-13.7, +3.4] |
| order 1 FLT (r2) | +1.5 [-1.2, +4.8] | +7.2 [+2.8, +12.6] | -5.8 [-11.0, -1.5] |
| order 2 FLT (r1) | +1.5 [-1.2, +4.8] | +5.4 [+1.3, +10.4] | -3.9 [-8.2, -0.4] |
| order 2 lean4lean (r2) | +10.4 [+3.6, +17.7] | +12.4 [+5.5, +20.0] | -2.0 [-8.5, +4.5] |

pass@8 versions: runs/N4C/report_tables.md and compare_tables.md. Part of the smaller 8B gain over the base is the higher 8B base: the frozen 8B base already produces checkable theorems in most samples (no-theorem share 0.16 / 0.13 against 0.00 after training), while the frozen 1.7B base scored 0.0 on lean4lean.

### Transfer before own training (7b item 7)

| repository | other repository only, minus base: 8B | 1.7B | own stage minus base: 8B | 1.7B | share already given by the other: 8B | 1.7B |
|---|---|---|---|---|---|---|
| FLT (order 1) | +1.2 [-1.2, +4.1] | +6.0 [+1.8, +11.1] | +1.5 [-1.2, +4.8] | +7.2 [+2.8, +12.6] | not defined (own-stage gain not above 0 at 95%) | 0.82 [0.44, 1.20] |
| lean4lean (order 2) | +9.2 [+2.7, +16.4] | +11.1 [+4.8, +18.1] | +10.4 [+3.6, +17.7] | +12.4 [+5.5, +20.0] | 0.88 [0.54, 1.19] | 0.89 [0.70, 1.03] |

### Other figures, each beside the 1.7B figure (item rule; the strict-rule versions and the pass@8 rows are in runs/N4C/compare_tables_strict.md and compare_tables.md)

First stage gain (base -> first stage) and the first stage after the second (no evidence about forgetting: one step, one seed), pass@4:

| | 8B | 1.7B | 8B minus 1.7B |
|---|---|---|---|
| first stage gain, lean4lean (order 1) | +7.1 [+0.9, +13.8] | +12.1 [+5.1, +20.0] | -5.0 [-13.7, +3.4] |
| first stage gain, FLT (order 2) | +1.5 [-1.2, +4.8] | +5.4 [+1.3, +10.4] | -3.9 [-8.2, -0.4] |
| first stage after the second, lean4lean (order 1) | +1.9 [-1.4, +6.2] | -0.5 [-3.5, +2.7] | +2.4 [-2.5, +8.7] |
| first stage after the second, FLT (order 2) | +0.6 [+0.0, +1.9] | +0.9 [-0.6, +3.1] | -0.3 [-2.6, +1.9] |

Main figure without the gate items whose ground truth fails the strict rule (gate 45 / 78; N4B's draw for this subset, the same for both models), pass@4:

| repository | 8B | 1.7B | 8B minus 1.7B (secondary) |
|---|---|---|---|
| FLT | +0.3 [-3.0, +3.9] | +1.3 [-1.3, +3.9] | -1.0 [-4.2, +2.6] |
| lean4lean | +1.9 [-1.9, +6.8] | +2.0 [-0.5, +5.5] | -0.2 [-6.5, +5.8] |
| mean | +1.1 [-1.5, +4.1] | +1.7 [-0.2, +3.8] | -0.6 [-4.2, +2.9] |

Per row (all items; descriptive, as in N4B): share of items with one distinct candidate among 8, and share of samples without a checkable theorem; 8B / 1.7B, then 8B minus 1.7B (secondary; paired by item, 95% percentile interval, bootstrap over all items within stage, 10,000 resamples, one draw for both models, seed 20261228):

| row | one distinct: lean4lean | FLT | no checkable theorem: lean4lean | FLT |
|---|---|---|---|---|
| frozen base | 0.000 / 0.000 (+0.000 [+0.000, +0.000]) | 0.000 / 0.012 (-0.012 [-0.035, +0.000]) | 0.161 / 0.189 (-0.029 [-0.082, +0.023]) | 0.132 / 0.149 (-0.016 [-0.069, +0.037]) |
| order 1 after lean4lean | 0.129 / 0.014 (+0.114 [+0.043, +0.200]) | 0.071 / 0.024 (+0.047 [+0.000, +0.106]) | 0.000 / 0.000 (+0.000 [+0.000, +0.000]) | 0.001 / 0.000 (+0.001 [+0.000, +0.004]) |
| order 1 after lean4lean, FLT | 0.143 / 0.014 (+0.129 [+0.057, +0.214]) | 0.094 / 0.035 (+0.059 [+0.000, +0.118]) | 0.000 / 0.000 (+0.000 [+0.000, +0.000]) | 0.000 / 0.000 (+0.000 [+0.000, +0.000]) |
| order 2 after FLT | 0.129 / 0.014 (+0.114 [+0.043, +0.200]) | 0.059 / 0.024 (+0.035 [+0.000, +0.082]) | 0.000 / 0.000 (+0.000 [+0.000, +0.000]) | 0.000 / 0.000 (+0.000 [+0.000, +0.000]) |
| order 2 after FLT, lean4lean | 0.114 / 0.029 (+0.086 [+0.029, +0.157]) | 0.059 / 0.012 (+0.047 [+0.012, +0.094]) | 0.000 / 0.000 (+0.000 [+0.000, +0.000]) | 0.000 / 0.000 (+0.000 [+0.000, +0.000]) |

Trivial stratum (FLT only, 7 items; lean4lean has none), pass@4, reported only; 8B minus 1.7B secondary, paired by item, 95% percentile interval (bootstrap over the 7 items, 10,000 resamples, one draw for both models, seed 20261229):

| row | 8B | 1.7B | 8B minus 1.7B (secondary) |
|---|---|---|---|
| frozen base | 63.06 | 65.10 | -2.04 [-18.98, +11.02] |
| order 1 after lean4lean | 81.63 | 49.80 | +31.84 [+7.35, +61.22] |
| order 1 after lean4lean, FLT | 71.43 | 54.08 | +17.35 [+0.00, +45.92] |
| order 2 after FLT | 82.65 | 61.22 | +21.43 [+3.06, +50.00] |
| order 2 after FLT, lean4lean | 82.45 | 55.92 | +26.53 [+1.22, +56.53] |

On lean4lean, every trained 8B row repeats one candidate across all 8 samples on more items than 1.7B does (8B minus 1.7B +0.086 to +0.129 of items, each 95% interval above 0). On FLT the differences are smaller (+0.035 to +0.059) and only order 2 after FLT, lean4lean has an interval above 0 (+0.047 [+0.012, +0.094]); the other three trained rows' intervals reach 0. Both frozen bases fail to produce a checkable theorem in a similar share of samples (0.13-0.19; 8B minus 1.7B -0.029 [-0.082, +0.023] on lean4lean, -0.016 [-0.069, +0.037] on FLT), and no trained row does. On the 7 trivial FLT items the trained 8B rows score 17-32 points above 1.7B's, but with 7 items the intervals are wide (lower ends 0.0 to +7.4, upper ends +46 to +61): the difference is above 0 for three of the four trained rows and reaches 0 for order 1 after lean4lean, FLT. All of these differences are secondary and descriptive; none bears on the main figure or its reading.

### Unchecked samples

14 samples had a candidate that the checker neither passed nor failed (timeouts and REPL crashes, all lean4lean gate items: f68a94e0 in o1r1 (1), o2r1 (8 of 8) and o2r2 (1); 9e71a7ac in o2r1 (3); 7830ad0e in o2r1 (1); runs/N4C/unchecked.json). They count as failures (7a item 4). Upper bound with all 14 counted as solved: main mean -0.7 [-3.4, +2.1] (lean4lean -1.6 [-6.2, +2.7], since most unchecked samples sit in the row before lean4lean's own stage); reading still "too little". The same item f68a94e0 also had 7 of 1.7B's 8 unchecked samples in N4B.

## What a full stream could detect at the measured gain (n4a/gain_sim.py; T 10, 60 test items per stage, 2 seeds)

| own-stage gain (pts) | share lost r | true F | power |
|---|---|---|---|
| 0.8 (point estimate) | 1.0 | 0.78 | 0.36 |
| 0.8 | 0.5 | 0.39 | 0.08 |
| 0.8 | 0.25 | 0.20 | 0.06 |
| -1.3 (lower end) | - | - | no positive gain: nothing to lose |
| 3.1 (upper end) | 1.0 | 3.16 | 1.00 |
| 3.1 | 0.5 | 1.61 | 0.81 |
| 3.1 | 0.25 | 0.81 | 0.27 |

## Cost (7b item 8)

Price: USD 2.19 per hour, Runpod A100-SXM4-80GB on demand (pod created by andy's operator session; hive answer-1). Rates measured on the 8B units: base row 1.305 s/sample, adapter rows 1.609 s/sample (including about 5-15 minutes per adapter row of LoRA merge and vLLM load from the pod's network volume, at 0% GPU), training 4.347 s per item for 2 epochs.

| | GPU-hours | USD |
|---|---|---|
| 8B pilot as run (training + generation units) | 4.16 | 9.11 |
| full 8B stream (T=10, 2 seeds) | 61.5 | 134.69 |
| full 8B stream without raft-lean-squad and EquiVM (T=8, 2 seeds) | 41.4 | 90.67 |

Setup, idle and copying time come on top (pod log).

## Pod log (7b item 8)

| event | time (UTC) |
|---|---|
| pod created (andy's operator session) | 2026-12-26 21:56:21 |
| first login | 21:59:00 |
| setup (venv from the lock, Qwen3-8B download, revision b968826d, smoke test) done | 22:10:08 |
| first unit start (order 1 lean4lean training) | 22:10:14 |
| units (minutes): o1 train lean4lean 17.97, o1r1 31.48, o1 train FLT 20.49, o1r2 21.06, o2 train FLT 22.38, o2r1 44.94, o2 train lean4lean 29.00, o2r2 35.57, base r0 26.98 | |
| last unit end = last GPU use | 2026-12-27 02:20:19 |
| final copy verified on both sides; last login (about) | 02:25:48 |
| pod auto-stop (not deleted; hand-back block could not be posted), no restarts | 10:26:15 |
| pod and volume terminated by andy | about 19:50 |

- Hours against the 12-hour limit (first login to last GPU use): **4.36 h**; to the last login 4.45 h.
- Idle: 2.7 min from creation to first login; 11.1 min of setup without GPU work; about 10 s between units; inside the units the GPU was idle during each adapter row's merge and model load (about 13 min in o1r1, longer in o2r1 and o2r2 when the network volume was slow) and during the slow model load of order 2's lean4lean training (about 12 min); this time is part of the unit minutes and of the GPU-hours above.
- Estimated cost to the last GPU use: USD 9.63 from pod creation (4.40 h) and USD 9.54 from first login (4.36 h).
- After the last GPU use the pod idled until its auto-stop at 2026-12-27 10:26:15Z (about 8.1 h), because the hand-back block, ready at about 02:30Z, could not be posted: pop-os's Tailscale key had expired at 02:17:48Z and cut it off from the hive (hive record ConnectTimeout on every attempt, 144 tries from 02:28Z to 16:35Z on 2026-12-27; log pop-os:/home/openclaw/research-agent/projects/nsdt-fv/artifacts/N4C/block_retry.log). I did not log in after 02:25:48Z.
- **Final cost: USD 28.28** (chief of staff, 2026-12-28; it replaces an earlier reading of USD 28.23 = USD 27.40 GPU + USD 0.84 disk taken before the vm3 copy): 12.5 GPU-hours up to the auto-stop, then disk while stopped, until andy had the pod terminated at about 19:50Z on 2026-12-27. Split: about USD 9.6 up to the last GPU use, about USD 17.7 idle from 02:20Z to the 10:26Z auto-stop, the rest disk and small items. A little over the ~USD 25 limit; the overrun is idle time after the work was done, not GPU work. Nothing is running or billing since the termination.

Off the pod (who, when): (1) by me, during the run, per unit to pop-os and Ilya's pod (gens, adapters; each checksum-checked), and the final copy of run/ and logs to pop-os 2026-12-27 02:22-02:25:48Z, checked on both sides; (2) by andy's host session, after the pod had stopped, a full copy of /workspace/n4c to vm3:/root/backups/nsdt-fv-n4c-8b/n4c (4.0 GB: 5 result sets, 4 adapters with epoch checkpoints, logs, code, prep, cfg, unit_times.json), checked there against final.sha256 (101 files) and SHA256SUMS (11 files).

Where the outputs are: pop-os:/home/openclaw/research-agent/projects/nsdt-fv/artifacts/N4C/final (run/ and logs, 101 files; checksum list artifacts/N4C/final.sha256, sha256 9c68ebf5...); Ilya's pod ~/n4c/run (generations and checks); vm3:/root/backups/nsdt-fv-n4c-8b/n4c (andy's copy, all of /workspace/n4c); runs/N4C/pod_outputs.sha256 lists the files that stay out of the repository.

## Limits

- One training seed per order, one pilot; gate items only (69 lean4lean, 78 FLT), so intervals are wide; the reading rule decides on the interval.
- The 8B model used the 1.7B recipe and generation settings unchanged (7b item 1). A recipe tuned for 8B (learning rate, epochs) might learn more per stage; this pilot does not test that and the plan forbade tuning.
- The higher 8B base leaves less room on these items, and FLT barely moves under any training; the per-stage gain is small for a different reason than in N4B (there: the 1.7B base could not produce the format; here: the base already partly can).
- The pod watcher (n4c_watch.sh) had a flaw: its `pgrep -fc 'n4c_queue.sh'` also counted the ssh `bash -c` that ran it, so its "queue not running" wake could never fire. The 10-minute GPU-idle wake covered a dead queue (and fired four times as false alarms during merge and model loading). No unit was affected; fix before reuse.
- Nothing of the rented pod's address, port or id is in the repository (the id had slipped into the price-source text of compare.json and compare_tables*.md; removed in review round 1, and n4c_report.py and a test now refuse it; it remains in the earlier commits 10b9607-be7a17c of this unmerged branch, so a squash merge would keep it out of main's history); no token or key was put on the pod; no source or proof text of the repositories is committed (outcomes carry hashed ids only).

## Code and refs

- Plan: docs/N_PLAN.md section 7b (ab59ddf). Code: nsdt_fv/n4c (queue, setup, bundle, dry run, sync, check loop, watcher, collect, report), unchanged since ab59ddf except n4c_report.py's reporting additions in review rounds 1 and 2 (see A1).
- Commands (pop-os, repository root): `bash nsdt_fv/n4c/n4c_collect.sh` (bundle sha256 d6f4f8dd...); `python3 -m nsdt_fv.n4c.n4c_report --price 2.19 --price-source 'Runpod A100-SXM4-80GB on demand, USD 2.19/h for the rented pod (hive answer-1)'` (one full run regenerates every file under runs/N4C except pod/ and popos/); `python3 -m pytest -q` (full suite).
- Outputs: runs/N4C/report.json, report_strict.json, report_tables.md, report_tables_strict.md, unchecked.json, compare.json, compare_tables.md, compare_tables_strict.md, pod/ (outcomes, configs, logs, check summaries), pod_outputs.sha256, SHA256SUMS.

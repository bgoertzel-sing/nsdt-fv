# N4B: does the model learn enough per new stage? (nsdt-fv N4 step B, small GPU pilot)

Order t-2026-12-26-nsdt-fv-n4b-pilot. Branch hive/t-2026-12-26-nsdt-fv-n4b-pilot on e4b9924 (N4A revision 2).

## Summary

The pilot measured how many points of pass@4 Qwen3-1.7B (arm B2, N3's recipe) learns from a new repository stage that it did not already have just before it. That stage gain had to be about 10 points for step A's full stream to measure 5 points of forgetting. It is not. The second stage of each order added +1.3 points on FLT and +1.3 on lean4lean, with a mean of **+1.3 points (95% interval -0.2 to +3.0)**. The interval lies entirely below 10, so the reading fixed beforehand in N_PLAN 7a is **"too little"**. The result is not a go for the full stream.

Most of what one stage teaches already transfers to the other repository. The first stage raises the other repository too: lean4lean rose from 0.0 to 11.1 after FLT-only training, and FLT rose from 2.3 to 8.2 after lean4lean-only training. That is mainly the answer format, so little stage-specific gain remains to be forgotten. At a gain of about 1.3 points, a full stream (10 stages, 2 seeds, about 39 GPU-hours on the RTX 3090) would detect total forgetting with power 0.79 and half-forgetting with power 0.25. The pilot used 2.94 of its 8 GPU-hours. One cell of the pilot was not fully checked: in order 1 after lean4lean, the Lean checker crashed or timed out on 8 lean4lean samples (7 of them on one item), which count as failures under the fixed rule. They cannot change the main figure or the reading; counted as solved, they would raise that row's lean4lean pass@4 from 12.1 to at most 14.3 (section "Unchecked samples"). As the order requires for "too little", the report includes a sketch of an 8B run with rental prices; nothing was rented. andy now needs to decide what comes next.

## Self-check

- **A1 done.** The amendment (docs/N_PLAN.md section 7a) was committed as 45d4dcb at 2026-12-26T11:55:18Z. In runs/N4B/pod/queue.driver.log, the first N4B generation (base row) started at 11:55:45Z and the first training step started at 12:34:44Z (`UNIT qwen3-1.7b__order1__s1-lean4lean__train start`). The only later commit, fe68a8b (12:28:17Z), adds two files: n4b_collect.sh and n4b_watch.sh (`git diff --stat 45d4dcb fe68a8b`).
- **A2 done.** runs/N4B/pre/canary.json (identical to runs/N4B/pod/canary.json since revision 2, see "Revision 2") shows 769 of 775 ground truths passing the checker. The 6 that fail (4 lean4lean test, 2 wake) are listed by hash; all fail with 'unexpected end of input' because C2's parser cut the proof. The sorry, done and fresh-axiom negative probes never meet the rule (36 of 36). The 12 fresh-axiom negatives pass the bare checker but are rejected by the axiom audit (canary.json negatives_passed 12). The baseline canaries behave as expected: the true statement is closed and the false one is not, in both stages. Trivial items are set apart: 7 in FLT and 0 in lean4lean (runs/N4B/pre/sets_public.json). One lean4lean test item has a proof identical to a training proof and is excluded. In the GPU rows, 8 samples were never judged by the checker (REPL crash or timeout, all in order 1 after lean4lean, lean4lean gate items f68a94e0 with 7 of 8 and 4ad02ba9 with 1); they count as failures under N_PLAN 7a item 4 and are listed with their effect in runs/N4B/unchecked.json and the section "Unchecked samples".
- **A3 done.** runs/N4B/pre/guard.json reports `passes: true` for both lean4lean@n4b (282 examples) and FLT@n4b (338). The N1 rule raised 0 and the Lean guard raised 0. Injected test-statement and held-out-proof copies were caught 200 of 200 by the N1 rule. Step A named no shared keys in these two repositories (N_PLAN 7a item 1), so none were removed.
- **A4 done.** Main figure (below; runs/N4B/report.json): FLT +1.3 [-1.3, +3.9], lean4lean +1.3 [-0.3, +3.6], mean +1.3 [-0.2, +3.0]. Values are unbiased pass@4 from 8 samples with a 95% percentile bootstrap over parent proofs (items).
- **A5 done.** The tables below give own stage against the frozen base in pass@8 and pass@4, the first stage's gain, the share of items with one distinct candidate, and the share of samples without a checkable theorem. Order 1 lean4lean's own-stage figure is a lower bound because of the unchecked cell: counted as solved, the 8 unchecked samples would make it +14.3 [+7.0, +22.5] in pass@4 (reported +12.1) and +15.9 [+7.2, +24.6] in pass@8 (reported +13.0) (runs/N4B/unchecked.json).
- **A6 done.** The reading is "too little": the mean's interval [-0.2, +3.0] lies below 10. The figure and step A's simulation (n4a/gain_sim.py at the point estimate and both interval ends; T 10, 60 test items per stage, 2 seeds) are in the table "What a full stream could detect".
- **A7 done.** The table "First stage after the second" reports order 1 lean4lean at -0.5 [-3.5, +2.7] and order 2 FLT at +0.9 [-0.6, +3.1], marked as no evidence about forgetting. The order 1 figure depends on the unchecked cell: with its 8 samples counted as solved it would be -2.7 [-7.4, +1.4] (runs/N4B/unchecked.json). Order 2 is unaffected.
- **A8 done.** Measured from the pilot's unit times, the full stream of step A needs 38.9 GPU-hours (RTX 3090; 10 stages, 2 seeds). Without raft-lean-squad and EquiVM it needs 26.6 (table "GPU hours").
- **A9 done.** The 8B sketch is in section "8B cost sketch". Prices come from runpod.io/pricing, fetched 2026-12-26T11:58Z. Nothing was rented.
- **A10 done.** `python3 -m nsdt_fv.n4b.n4b_report` and `--rule strict --sim-reps 0`, re-run from the committed runs/N4B/pod/outcomes.jsonl.gz (6200 per-sample outcomes) into /tmp, give report.json, report_strict.json and both tables byte-identical to the committed ones (`cmp`). runs/N4B/SHA256SUMS lists every file in runs/N4B, and `sha256sum -c` reports OK. The pod bundle's own checksums are in runs/N4B/pod_outputs.sha256 (150 files). Revision 2: `python3 -m nsdt_fv.n4b.n4b_unchecked` reruns the unchanged n4b_report.py and asserts that the reported case equals the committed report.json and report_strict.json, then writes runs/N4B/unchecked.json.
- **U1 done (not violated).** Items, sets, orders, measures and the reading rule were frozen in 45d4dcb before any output existed. No later commit changes docs/N_PLAN.md, the item or set code, or n4b_report.py. Outside runs/N4B, the later commits touch n4b_collect.sh, n4b_watch.sh, this report, and in revision 2 n4b_collect_pod.py (the canary hashing), the new n4b_unchecked.py and tests/test_N4B.py. No reported figure changed in revision 2.
- **U2 done (not violated).** The result is reported as "too little" and explicitly not as a go.

Standing checks:
- Everything committed: yes. `git status` was clean after the final commit on hive/t-2026-12-26-nsdt-fv-n4b-pilot. As the order says, the branch was committed but not pushed; the refs are posted.
- Checksums pass: yes, `sha256sum -c SHA256SUMS` in runs/N4B.
- Credit: yes, see the Credit section.
- No note or chat text in the repository: yes. The working notes stay in projects/nsdt-fv/N4B_STATE.md, outside the repository. No source or proof text of either repository and no model candidate text is committed. Items, candidates and non-standard axioms appear only as hashes, and outcomes.jsonl.gz holds per-sample verdicts and hashes. In revision 1 this was not true for runs/N4B/pod/canary.json, which listed 37 lean4lean axiom and sorried-lemma names in clear. Revision 2 hashes that file, and a test now checks every axiom list under runs/N4B. The earlier commit c047343 still contains the clear names in its history; see "Revision 2". The keep-alive and watcher logs in runs/N4B/popos are machine logs.
- Full test suite: yes. `python3 -m pytest -q nsdt_fv/tests` passed all 154 tests with exit 0, including tests/test_N4B.py (runs/N4B/pytest.log, revision 2).
- Numbers from final runs only: yes. Every number comes from the single completed queue (base, order 1, order 2) and the collected bundle 7223747c; no unit was rerun and no sample was rechecked. The upper bounds in "Unchecked samples" are computed from those same outcomes.

## Question and method

Order t-2026-12-26-nsdt-fv-n4b-pilot, step B of N4 (goal 2026-11-27-nsdt-fv), approved by andy on 2026-12-26. Step A
(reports/N4A.md) found that 5 points of forgetting are measurable only if each stage teaches about 10 points of pass@4 the
model did not have just before. This pilot measures that gain on two new repositories and nothing else. Base: e4b9924
(N4A revision 2; N4A is not merged into main, so the branch starts from it as the order allows).

1. **Items** (nsdt_fv/n4b/n4b_members.py on pop-os; n4b_extract.py on the pod). The last name-level window of each
   repository (N4A's rule) at its end commit: lean4lean@d0d21c1f (352 new names) and FLT@86225c8a (423). Split by plan 5.2
   (the last 20% by entry date are test). On the pod, at the window end commits N4A had built (their packages were
   fetched and built again, because N4A's queue had removed them to save disk: runs/N4B/pre/build_times.csv), the window
   scanner located every name, C2's parser cut its statement, proof and file prefix, and the plan's Appendix A fallback
   extractor (N4A's port) confirmed a Lean theorem and gave its project dependencies (C2's curated context). All 775
   members were extracted; none was dropped. Whole-proof items only.
2. **Checker** (n4b_repl_setup.sh, n4b_pipeline.sh). leanprover-community/repl at the tags v4.36.0 (lean4lean) and
   v4.37.0-rc1 (FLT), built with those toolchains; N2's checker (n2/n2_check.py, unchanged) with N3's axiom audit.
3. **Prompts, guard** (n4b_prep.py). C2/N2's prompt code unchanged (c2_lib): curated context for generation; training
   records with both variants (curated and BM25 + bge-small retrieved) as N3 trained, test proofs redacted from training
   prefixes and test declarations shown by statement only. Leak guard: N2's guard per training set, held out = both
   stages' test items plus C1's 686 test and benchmark obligations.
4. **Sets** (n4b_sets.py), frozen before any generation: trivial (baseline tactic list closes it) and identical-proof
   exclusions set apart; seeded generation order.
5. **Amendment** docs/N_PLAN.md section 7a, commit 45d4dcb (11:55:18Z), before the first generation (11:55:45Z) and the
   first training step.
6. **GPU** (n4b_queue.sh: N3's queue, recipe and code unchanged; n4b_checkloop.sh beside it): frozen base row; order 1
   lean4lean then FLT (training seed 1); order 2 FLT then lean4lean (training seed 2); every row on both test sets, 8
   samples. Both keep-alives ran (in-pod ka_pod.sh; pop-os loud keep-alive), a pod-up check preceded the GPU start,
   everything under /home/jovyan/n4b with done markers, memguard on the Lean REPLs. A GPU-free check before the start
   was run but not logged. runs/N4B/popos/podup.log records the GPU model and the home volume's disk use (the 71% and
   76% there are disk, not GPU use), so the committed evidence does not show the GPU was free.
7. **Report** (n4b_collect_pod.py on the pod; n4b_report.py on pop-os from the committed per-sample outcomes).


## Results

Item rule (N_PLAN 7a item 4): runs/N4B/report.json and report_tables.md. Strict rule beside it: runs/N4B/report_strict.json and report_tables_strict.md, where the main figure is unchanged (+1.3 [-0.2, +3.0]).


Gate items: lean4lean 69, FLT 78 (trivial apart: 0, 7; identical-proof exclusions: 1, 0). Points of unbiased pass@4 from 8 samples; 95% percentile interval, bootstrap over items within stage (10000 resamples, seed 20261226).

## Main figure: gain of the second stage over the row just before it

| repository | gain [95% CI] |
|---|---|
| FLT (order 1: after lean4lean -> after FLT) | +1.3 [-1.3, +3.9] |
| lean4lean (order 2: after FLT -> after lean4lean) | +1.3 [-0.3, +3.6] |
| mean | +1.3 [-0.2, +3.0] |

Reading (fixed in N_PLAN 7a): **too little** (threshold 10 points on the mean's interval).

## Accuracy matrix (pass@4 / pass@8, gate items)

| row | lean4lean | FLT |
|---|---|---|
| frozen base | 0.0 / 0.0 | 2.3 / 3.9 |
| order 1 after lean4lean | 12.1 / 13.0 | 8.2 / 9.0 |
| order 1 after lean4lean, FLT | 11.6 / 13.0 | 9.5 / 11.5 |
| order 2 after FLT | 11.1 / 13.0 | 7.7 / 7.7 |
| order 2 after FLT, lean4lean | 12.4 / 14.5 | 8.6 / 10.3 |

## Own stage against the frozen base

| stage | pass@8 | pass@4 |
|---|---|---|
| order 1 lean4lean (own row r1) | +13.0 [+5.8, +21.7] | +12.1 [+5.1, +20.0] |
| order 1 FLT (own row r2) | +7.7 [+2.6, +14.1] | +7.2 [+2.8, +12.6] |
| order 2 FLT (own row r1) | +3.9 [+0.0, +9.0] | +5.4 [+1.3, +10.4] |
| order 2 lean4lean (own row r2) | +14.5 [+7.2, +23.2] | +12.4 [+5.5, +20.0] |

## First stage gain (base -> after the first stage; includes learning the answer format)

| | pass@4 |
|---|---|
| lean4lean (order 1, base -> after lean4lean) | +12.1 [+5.1, +20.0] |
| FLT (order 2, base -> after FLT) | +5.4 [+1.3, +10.4] |
| mean | +8.7 [+4.6, +13.4] |

## First stage after the second (no evidence about forgetting: one step, one seed)

| | pass@4 |
|---|---|
| lean4lean (order 1): after FLT minus after lean4lean | -0.5 [-3.5, +2.7] |
| FLT (order 2): after lean4lean minus after FLT | +0.9 [-0.6, +3.1] |

## Other stage before its training (row 1 minus base)

| | pass@4 |
|---|---|
| FLT after lean4lean minus base (order 1) | +6.0 [+1.8, +11.1] |
| lean4lean after FLT minus base (order 2) | +11.1 [+4.8, +18.1] |

## Per row: share of items with one distinct candidate among 8; share of samples without a checkable theorem

| row | one distinct: lean4lean | FLT | no checkable theorem: lean4lean | FLT |
|---|---|---|---|---|
| frozen base | 0.000 | 0.012 | 0.189 | 0.149 |
| order 1 after lean4lean | 0.014 | 0.024 | 0.000 | 0.000 |
| order 1 after lean4lean, FLT | 0.014 | 0.035 | 0.000 | 0.000 |
| order 2 after FLT | 0.014 | 0.024 | 0.000 | 0.000 |
| order 2 after FLT, lean4lean | 0.029 | 0.012 | 0.000 | 0.000 |

## Main figure without items whose ground truth fails the strict rule (gate 45 / 78)

FLT +1.3 [-1.3, +3.9]; lean4lean +2.0 [-0.5, +5.5]; mean +1.7 [-0.2, +3.8]

## Trivial stratum (pass@4, reported only)

| row | lean4lean | FLT |
|---|---|---|
| frozen base | - | 65.1 |
| order 1 after lean4lean | - | 49.8 |
| order 1 after lean4lean, FLT | - | 54.08 |
| order 2 after FLT | - | 61.22 |
| order 2 after FLT, lean4lean | - | 55.92 |

## GPU hours

Pilot: 2.94 GPU-hours (units: {'base': 38.99, 'o1r1': 16.28, 'o1r2': 17.93, 'o2r1': 23.95, 'o2r2': 17.64}, training {'qwen3-1.7b__order1__s1-lean4lean__train': 15.95, 'qwen3-1.7b__order1__s2-FLT__train': 14.64, 'qwen3-1.7b__order2__s1-FLT__train': 14.74, 'qwen3-1.7b__order2__s2-lean4lean__train': 16.47} minutes). Rates: base 1.887 s/sample, adapter rows 0.917 s/sample, training 2.99 s per item (2 epochs).

| stream | T | base row h | per seed h | total, 2 seeds |
|---|---|---|---|---|
| full_stream | 10 | 4.37 | 17.26 | 38.9 |
| full_stream_without_raft_EquiVM | 8 | 3.4 | 11.59 | 26.6 |

## What a full stream could detect at the measured gain (n4a/gain_sim.py; T 10, 60 test items per stage, 2 seeds)

| own-stage gain (pts) | share lost r | true F | power |
|---|---|---|---|
| 1.3 | 1.0 | 1.34 | 0.79 |
| 1.3 | 0.5 | 0.68 | 0.25 |
| 1.3 | 0.25 | 0.34 | 0.10 |
| -0.2 | - | - | no positive gain: nothing to lose |
| 3.0 | 1.0 | 3.06 | 1.00 |
| 3.0 | 0.5 | 1.56 | 0.77 |
| 3.0 | 0.25 | 0.79 | 0.22 |

## Reading

The reading is **too little**. Mean stage gain is +1.3 points with a 95% interval of [-0.2, +3.0], below the 10 points step A needs. The first stage's gain over the base is larger (mean +8.7 [+4.6, +13.4]), and most of it transfers to the other repository before that repository is trained: FLT rose +6.0 after lean4lean training, and lean4lean rose +11.1 after FLT training. So the first stage mostly teaches the answer format and general Lean habits, and the second stage adds little that belongs to it. With 1.7B, N3's recipe and these stage sizes, a full stream could detect only near-total forgetting (power 0.79 at r = 1, 0.25 at r = 0.5). This is not a go for the full stream.

## 8B cost sketch (A9; a sketch, nothing rented)

The sketch assumes Qwen3-8B with the same B2 LoRA recipe, the same stream design and 8 samples. Its hours are estimated, not measured. Per unit, compute scales with parameters by about 8.2 / 1.7 ≈ 4.8x. An 8B LoRA at 5,120 tokens does not fit a 24 GB RTX 3090 without quantization, so the sketch assumes a 48 to 80 GB card. Taking an A100 80GB as roughly 2x a 3090 on this workload (bf16 training and bandwidth-bound generation), the 8B hours are about 2.4x the measured 1.7B 3090-hours. The real factor could plausibly lie between 1.5x and 4x.

| run | 1.7B on RTX 3090, measured (h) | 8B on A100 80GB, sketch (h) | cost at A100 PCIe 80GB $2.09/h | at A100 SXM $2.19/h |
|---|---|---|---|---|
| this pilot again at 8B | 2.94 | ~7 | ~$15 | ~$15 |
| full stream without raft-lean-squad, EquiVM (T 8, 2 seeds) | 26.6 | ~64 | ~$134 | ~$140 |
| full stream (T 10, 2 seeds) | 38.9 | ~93 | ~$195 | ~$205 |

Alternatives at the same source: an L40S 48GB costs $1.09/h; at an assumed ~1.5x a 3090, the full stream takes ~125 h and ~$135. An H100 SXM costs $4.39/h; at ~3.5x a 3090, it takes ~53 h and ~$235. Prices are Runpod on-demand Pod per GPU-hour from https://www.runpod.io/pricing, fetched 2026-12-26T11:58Z. The cheapest next step would be an 8B rerun of this pilot (~7 A100-hours, ~$15), to see whether a larger model learns more per stage before the full stream is costed. That needs andy's approval and a spend decision; under this order no rental is allowed.

## Limits

- One training seed per order and one second-stage gain per repository. The intervals cover item sampling only, not training-seed variance.
- Whole-proof items only. N1's finer obligations come from ntp-toolkit, which does not build on these Lean toolchains (N4A). The gate has 69 lean4lean items and 78 FLT items.
- lean4lean is scored under the item rule fixed beforehand: axioms within the standard three plus those of the item's own passing ground truth. The reason is that 20 of its 69 gate items have ground truths that use sorryAx or the repository's own axioms (18 of them sorryAx). Under the strict rule the main figure is the same. The variant "without items whose ground truth fails the strict rule" removes 24 lean4lean gate items (these 20 plus the 4 whose ground truth was cut, below), leaving 45. Without them the figure is +1.7 [-0.2, +3.8].
- The item rule is loose for the 18 lean4lean gate items whose ground truth depends on sorryAx. For them, a candidate that cites any sorried lemma of the repository counts as solved, since the audit sees only sorryAx, not which lemma. The strict figure is identical here, so this has no effect on the pilot. A full stream on lean4lean would need a finer rule, for example sorryAx only through the declarations the ground truth itself uses.
- Unchecked samples (section below): 8 samples in order 1 after lean4lean were never judged, which is an infrastructure failure and not a model failure. They count as failures, as fixed in 7a item 4. They lower that row's lean4lean figures by at most 2.2 points of pass@4. They do not touch the main figure, the reading or order 2.
- Six ground truths (4 lean4lean test, 2 wake) were cut by C2's parser ('unexpected end of input'). Their items stay in the gate with their statements intact. Their training records carry the cut proof.
- In the frozen base row, 19% of lean4lean samples and 15% of FLT samples had no checkable theorem. After any training this fell to 0, which is the format effect described in the reading.
- The 8B hours are an extrapolation from 1.7B measurements, not a measurement.
- Before the GPU start the pod was up (popos/podup.log, "before-gpu" line). The GPU-free check is not in the committed evidence (method step 6). The pilot used 2.94 GPU-hours against the cap of 8. Both keep-alives, the memguard and the check loop have been stopped (stop files ~/n4b/*.stop; runs/N4B/popos/keepalive.stop).

## Unchecked samples (revision 2)

All 8 unchecked samples are in order 1 after lean4lean, on lean4lean gate items (runs/N4B/unchecked.json):

| item | unchecked of 8 | distinct candidates | checker result | checked samples solved |
|---|---|---|---|---|
| f68a94e0 | 7 | 5 | prefix_timeout 5, prefix_crash 2 | 0 of 1 |
| 4ad02ba9 | 1 | 1 | timeout 1 | 0 of 7 |

For f68a94e0 the REPL could not elaborate the file prefix: runs/N4B/pod/memguard.log shows the REPL killed at 16.0 GB RSS at 13:12:49Z while that unit was being checked. The other rows checked all 8 candidates of this item and none of them passed. Every other row had 0 unchecked samples. N_PLAN 7a item 4 counts an unchecked candidate as a failure, so the reported figures are a lower bound for this row. The upper bound counts every unchecked sample as solved and reruns the unchanged n4b_report.py on that copy of the outcomes (same draws). No sample was rechecked.

| figure (item rule) | reported | upper bound |
|---|---|---|
| main figure, mean (and FLT, lean4lean) | +1.3 [-0.2, +3.0] | unchanged |
| reading | too little | unchanged |
| order 1 after lean4lean: lean4lean pass@4 / pass@8 | 12.1 / 13.0 | 14.3 / 15.9 |
| own stage vs base, order 1 lean4lean, pass@4 | +12.1 [+5.1, +20.0] | +14.3 [+7.0, +22.5] |
| first stage gain, mean | +8.7 [+4.6, +13.4] | +9.8 [+5.5, +14.6] |
| first stage after the second, order 1 lean4lean (A7) | -0.5 [-3.5, +2.7] | -2.7 [-7.4, +1.4] |

Under the strict rule the same rows move by the same amounts: order 1 lean4lean pass@4 goes from 10.6 to 12.8, and A7 order 1 goes from -0.2 to -2.4. The main figure is unchanged. The cross-stage rows and order 2 are not affected.

## Revision 2 (review 1)

- runs/N4B/pod/canary.json in revision 1 (c047343) held 37 lean4lean axiom and sorried-lemma names in clear in gt_not_strict[*].axioms. n4b_sets.py writes the raw names to ~/n4b/canary.json, and n4b_collect_pod.py copied that file unhashed. The pre-run copy runs/N4B/pre/canary.json was hashed when it was committed in 45d4dcb. I did that with an inline step that was not committed and is not recorded in my notes. Revision 2 adds that step as canary_pub in n4b_collect_pod.py, and the collector now uses it. Applying it to the collected copy reproduces runs/N4B/pre/canary.json byte for byte (`cmp`), and that file replaces the pod copy. As a result, runs/N4B/pod/canary.json no longer matches the copy inside the collected bundle 7223747c, which kept the names in clear; every other file in runs/N4B/pod still matches it. tests/test_N4B.py checks the hashing and that every axiom list under runs/N4B is standard or hashed. Commit c047343 is not on the GitHub remote, but it does contain the names. Removing them from history would mean rewriting the branch, which I have not done.
- The unchecked cell is disclosed with bounds (section above, A2, A5, A7, Limits).
- Limits corrected: the strict-GT variant removes 24 lean4lean gate items, not 20. Added a note on the item rule's looseness for sorryAx ground truths. The claim that the GPU was checked free is now stated as not evidenced.

## Code and refs

Branch hive/t-2026-12-26-nsdt-fv-n4b-pilot (committed, not pushed, as the order says). Base e4b9924 (N4A rev 2; main efef6bd does not yet contain N4A). Amendment 45d4dcb, watcher fe68a8b, report c047343, and revision 2 in the final commit. Code is in nsdt_fv/n4b/ (n4b_members, n4b_extract, n4b_repl_setup, n4b_pipeline, n4b_prep, n4b_sets, n4b_queue, n4b_checkloop, memguard, n4b_collect_pod, n4b_collect, n4b_watch, n4b_report, n4b_unchecked); tests are in nsdt_fv/tests/test_N4B.py. Outputs are in nsdt_fv/runs/N4B (SHA256SUMS; pod bundle sha256 7223747c37288268590da24127a3938df3d4cf192ba9989dc60c618e136add6b).

## Credit

- This repository: N2's checker and leak guard, N3's c3_train.py, c3_gen.py and queue, C2's parser and prompt code, N4A's window histories, fallback extractor port and gain_sim.py.
- External: Qwen3-1.7B (Qwen team, Apache-2.0); leanprover-community/repl; Lean 4, Lake, Mathlib and Batteries (Apache-2.0); BM25 and bge-small (BAAI, MIT) for the retrieved prompt variant.
- Repositories: digama0/lean4lean and ImperialCollegeLondon/FLT (Apache-2.0). Their source stays on the pod.
- Ilya Fedotov's JupyterHub notes: setsid launches, keep-alive and resumable queue.


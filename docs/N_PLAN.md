# N_PLAN: the G1 retry (N2) and the forgetting rerun (N3), fixed before any training

Written in N1 (order t-2026-12-23-nsdt-fv-n1-plan-extract, goal 2026-11-27-nsdt-fv), base 17c57cd. Nothing here was
trained or decided on model outputs: the only inputs are the C1 stream, C3's committed outcomes and times, and the
finer obligations extracted in N1. Numbers marked (sim) come from `nsdt_fv/n1/n1_sizes.py` (seed 20261223,
2,000 replicates) and are tabulated in `nsdt_fv/runs/N1/tables.md`; assumptions are listed in section 6.
Thresholds are the plan's (Table 4): G1 needs B6 at least 10 points pass@8 above the better frozen arm; G2 needs
forgetting F of at least 5 points.

## 1. Obligations

Two kinds of obligations, both reported everywhere:

- **whole**: C1's stream obligations (a theorem of a window snapshot, its file prefix, its statement), as C2/C3 used
  them. Test = C1's test obligations minus C3's 30 exclusions (proof identical to a training proof).
- **finer** (N1, `nsdt_fv/n1/n1_finer.py`), cut from the tactic proofs of wake and test obligations:
  - *have*: a local lemma `have h (binders) : T := proof`; statement = the hypotheses in scope, the binders, and T.
  - *branch*: the goal closed by the body of `case t =>`, `next =>` or a focusing dot; statement = that goal.
  - *step*: the goal before top-level tactic i >= 1 of the proof (one goal only); piece = the rest of the proof.
  Each statement is made standalone (hypotheses as binders, inaccessible names renamed, instance binders,
  universe parameters, let-bound or renamed hypotheses moved into a forall/let telescope opened by `intro`) and placed
  in the parent's namespace and file prefix. A finer obligation is **eligible** only if its ground-truth piece compiles
  in its snapshot (no error, no sorry) and its statement is not a duplicate within the snapshot.
- **trivial**: closed by the plan's baseline tactic list (section 7; 30 s). Trivial items of either kind are never in a
  gate; they are generated and reported as a stratum.

Term-mode proofs give no finer obligations: 1,213 of the 2,591 wake and test parents are term-mode, among them 256 of
the 260 iris-lean test proofs, so the iris-lean stages have no finer test items. N1 counts (runs/N1/tables.md):
1,574 eligible finer obligations, 391 from test proofs (288 non-trivial, from 108 proofs) and 1,183 from wake proofs
(1,162 kept by the L1 guard); 475 of the 493 whole test obligations are non-trivial.

**How a gate on finer obligations compares with the original gate.** A whole obligation asks for a proof of a
theorem from its statement. A finer obligation hands the prover a goal that the human proof has already reached, with
the hypotheses that proof introduced; it asks for one step, one case, or one local lemma. Finer items are therefore a
different and, on average, easier estimand, and they are not independent of each other (items of one proof share
context and difficulty). A G1 pass that rests on finer items shows that joint training teaches the project's local
proof steps; it does not show that it teaches whole proofs. For that reason N2 reports the G1 difference separately on
whole items, on finer items, and on the pre-registered combined set below, and the report must say which kinds carry a
pass.

## 2. N2: the G1 retry

**Base and arms** (as C2/C3): Qwen/Qwen3-1.7B. B0 frozen, curated context; B1 frozen, retrieved context; B6 joint LoRA
(r 32, all layers, 2 epochs, both context modes, C3's recipe and code `c3/c3_train.py`) on all training items of all
stages at once. Sampling as C3's G1: pass@8, temperature 0.6, top-p 0.95, reasoning budget 2,048 tokens for B0/B1, answer
cap 6,144. B6 evaluated in both context modes.

**Training set (B6):** `train_whole` + `train_finer` of `runs/N1/sets.json` (the L1-kept wake items of both kinds).
Prompts of finer wake items use their parent's redacted prefix (C1) and the standalone statement; the target is the
ground-truth piece.

**Test set:** every non-trivial eligible test item of both kinds, no sampling: `test_whole` + `test_finer` of
`sets.json` (ids per stage and sha256 there). The trivial strata `test_whole_trivial` and `test_finer_trivial`
are generated with the same settings and reported only.

**Measure and rule.** G1 difference = pass@8 of B6 in its better context mode minus pass@8 of the better of B0 and B1
(as C3), computed **pooled over the items of the combined test set** (equivalently, stage-stratified with weights
proportional to the stage's items). Interval: paired bootstrap over parent proofs within stages (a parent's whole
obligation and its finer items are resampled together), 10,000 resamples (plan section 7). **G1 passes if the
combined point estimate is at least +10 points.** Reported alongside, with intervals: the whole-only and finer-only
differences, the stage-average difference (C3's estimator), both context modes, and the trivial strata. If the
combined estimate passes and the whole-only estimate is below +10, the report says that G1 passes on the redefined
obligations only.

Why pooled rather than C3's stage average: the plan's statistics (section 7) compare arms by a paired bootstrap over
obligations, and the stage average gives the 15-item lean-formal-reasoning-program stages one eighth of the weight
each, which costs about a quarter of the precision (table below). This was fixed before any N2 data.

**Size (A3).** 95% half-width of the G1 difference (sim, pooled; frozen rate 7.5% as C3, 20% and 35% as finer items
may be easier; intra-parent correlation rho 0, 0.3, 0.6):

| test set | items (parents) | frozen 7.5%: rho 0 / 0.3 / 0.6 | frozen 20% | frozen 35% |
|---|---|---|---|---|
| **combined** (whole + finer, non-trivial) | 763 (583) | 2.6 / 2.8 / 3.0 | 3.1 / 3.4 / 3.7 | 3.5 / 3.8 / 4.0 |
| whole only (non-trivial) | 475 (475) | 3.4 | 4.1 | 4.4 |
| finer only (non-trivial) | 288 (108) | 4.2 / 5.0 / 6.0 | 5.1 / 6.2 / 7.2 | 5.5 / 6.8 / 8.0 |
| C3's 160 (reference, as run) | 160 (160) | 5.5 | 6.9 | 7.6 |
| combined, C3's stage average instead of pooled | 763 (583) | 3.2 / 3.4 / 3.5 | 3.7 / 4.0 / 4.3 | 4.2 / 4.5 / 4.6 |

The C3 row reproduces C3's measured intervals (pooled +/-5.0, stage average +/-6.5 at a frozen rate of 7.5%), which
checks the model. On the combined set the probability of a pass is 0.00 at a true difference of 0, at most 0.03 at +6,
about 0.5 at +10 (the threshold) and at least 0.97 at +14.

The combined set reaches a half-width of at most 4 points in all nine scenarios (4.0 in the worst: frozen rate 35%,
rho 0.6). Whole items alone reach it only at a low frozen rate (3.4 at 7.5%, 4.1-4.4 above); finer items alone do not
(best reachable 4.2 points, 5-8 under clustering): there are only 288 of them, from 108 proofs, and none in the iris-lean
stages.

**GPU hours (A6), one RTX 3090, from C3's measured rates** (runs/N1/gpu_hours.json; 884 test items including the
trivial strata, 8 samples): B0 and B1 with reasoning 14.3 h (3.63 s per sample, C3 G1), B6 training on 2,043 + 1,162
items for 2 epochs 2.3 h (1.27 s per example-epoch), B6 evaluation in both modes 1.6 h (0.40 s per sample): **about
18 GPU-hours**. The same model gives 4.3 h for C3's G1, which took 4.3 h.

## 2a. N2 amendments (order t-2026-12-23-nsdt-fv-n2-g1-retry), committed before any N2 training or generation

These amend section 2. They were written and committed before the first N2 training step and before any N2 model
output existed; nothing below was chosen with knowledge of an N2 outcome.

1. **Gate and the stage average.** The gate stays as written: the pooled difference on the combined test set
   (test_whole + test_finer), at least +10 points pass@8. C3's estimator, the stage average (mean over the stages
   that have items of the per-stage differences), is computed on the same combined set and reported beside it in the
   first lines of the report, with its interval. Decision by the point estimates:
   - both at or above +10: **pass**;
   - both below +10: **fail**;
   - one at or above +10 and the other below: **mixed**, not a pass; the humans decide.
2. **Training set.** Finer training items whose parent proof is not in the whole training pool (C3's pool after
   N1's guard, i.e. train_whole) are excluded (N1 review note 3: clean U32.value_lt_of_normalized#step1 and 15
   others, listed in runs/N2/sets.json). train_finer: 1,146 items (N1: 1,162). New sets and sha256 in
   runs/N2/sets.json (nsdt_fv/n2/n2_sets.py); the test sets are N1's, unchanged (same sha256).
2b. **Training set, L1 guard** (added after n2_prep.py's first run and before any training or generation): the
   LeanHoldoutGuard (C1/C3) raised on 18 finer training items (36 examples, both context variants): their pieces
   overlap the proof of a held-out obligation of the other window (e.g. clean@w1 Addition8 soundness_one_carry steps
   against clean@w2 Addition8 soundness). They are excluded (runs/N2/guard_drops.json; train_finer 1,128); the guard
   is re-run on the final set. N1's text rule is applied as N1 defined it, to the item's own text (statement and
   target): in run 1 it was also run over the prompts and matched 106 prompts, all of them distinctive test pieces
   (>= 40 characters, e.g. 'Nat.pow_le_pow_of_le (a:=2) (by norm_num) this') occurring in non-held-out text of the
   file prefix or context; no held-out whole proof occurs in any prompt or target (exact search). Run 1 is kept as
   runs/N2/guard_run1.json.
3. **Which arms are compared.** For each estimator (pooled, stage average), "B6 in its better context mode" and "the
   better of B0 and B1" are the arms with the higher value of that estimator on the combined set; the choice is held
   fixed inside the bootstrap. The breakdowns (whole only, finer only, each stage, trivial strata) use the arms chosen
   for the pooled gate, and every arm and mode is also reported on its own.
4. **Order of the work.** B6 training, then B6 evaluation in both context modes, then B0 and B1. Every generation
   unit visits the test items (both kinds and the trivial strata) in one seeded order (random.Random(20261223) over
   the sorted ids; runs/N2/sets.json generation_order), so any prefix covers every stage. B0 and B1 run in four
   interleaved quarters of that order (B0 q1, B1 q1, B0 q2, ...). No decision is taken on partial data.
5. **What counts as solved** (as C2/C3, made explicit): a sample's candidate passes the checker (no error, no
   'declaration uses sorry' warning) with the obligation's own statement (never the model's), and the axioms of the
   checked theorem (`#print axioms`) are among propext, Classical.choice and Quot.sound. A candidate whose theorem
   depends on any other axiom (sorryAx, an axiom the model declares, Lean.ofReduceBool from native_decide, ...) does
   not count; the number of passes dropped by this rule is reported. Finer obligations are checked as N1 checked
   them: the standalone statement in the environment just before the parent declaration (the parent's proof is not
   in that environment), helper lemmas of the model placed before it. A sample with no extractable candidate counts as
   a failure. Contexts never contain the held-out proof: curated and retrieved context exclude the parent
   declaration itself (c2_lib), and the file prefix ends before it.
6. **Interval.** Paired bootstrap over parent proofs within stages (a parent's whole obligation and its finer items
   resampled together; for the trivial strata, over their own parents), 10,000 resamples, seed 20261223; percentile
   95% interval. Missing cells (fewer than 8 samples, or a check that did not finish) are listed with their cause and
   count as failures; the report shows the effect of dropping them instead.
7. **A5 measurements.** The intra-proof correlation is the one-way ANOVA intraclass correlation of per-item solved
   indicators over parents with at least two combined-set items, for the better frozen arm, for B6 and for the
   difference; the finer frozen solve rate is the better frozen arm's pass@8 on test_finer. Note on the cluster
   count: every finer test item's parent is a test_whole item, so the combined set has 475 parent clusters (section
   2's table said 583, the sum of the two kinds' parent counts).

## 2c. N2 correction (order t-2026-12-26-nsdt-fv-g1-seed-fix), committed before any new generation

A correction of N2's measurement, not a new experiment. It was written and committed before the first regenerated
sample existed; nothing below was chosen with knowledge of a new outcome.

1. **Why.** In the reasoning mode c3_gen.py writes each answer in a second request, and N2 gave every second request
   the same seed (`sp2`, the config seed 0). Counted on N2's stored generations (884 items x 8 = 7,072 attempts per
   arm): every B6 attempt, both context modes, has the same empty reasoning (`<think>\n\n</think>`, 3 tokens), so all
   8 second requests of an item had the same prompt and the same seed; among same-item pairs with answers of at least
   64 tokens, 18,331 of 20,284 (curated) and 18,065 of 20,485 (retrieved) answers are identical, and 720 / 700 of 884
   items have one distinct answer. B0 and B1 reason: 0.42% (B0) and 0.54% (B1) of attempts share their reasoning
   signature (length, reasoning tokens, forced) with another attempt on their item, and none of those pairs has the
   same answer.
2. **What changes.** Only the second-request seed: attempt k on item i gets seed
   int(sha256("<config seed>|<i>|<k>")[:8], 16) mod 2^31 (c3_lib.answer_seed), recorded per sample as `answer_seed`,
   with a sha256 of the reasoning (`reasoning_sha`). A guard (c3_lib.repeat_guard, after every chunk) stops the run if
   two attempts on one item share a second-request seed, or if more than half of at least 200 long-answer same-item
   pairs with different reasoning have identical answers. Identical answers after identical reasoning with distinct
   seeds do not stop the run; they are counted and reported (that is the model's own agreement).
3. **What is regenerated.** B6 curated, then B6 retrieved, with N2's adapter (~/n2/g1/adapters/qwen3-1.7b,
   adapter_model.safetensors sha256 0beabcac40427126f9ae4652c45e4569e7d5dc0d0f043cac2dd2b9cf49983397, identical to
   its epoch_2), N2's prompts, configuration (config seed 0, temperature 0.6, top-p 0.95, reasoning budget 2,048,
   answer cap 6,144, 8 samples), generation order, checker and solved rule (2a.5).
4. **Frozen arms.** If at most 2% of B0's (or B1's) attempts have the same reasoning as another attempt on their
   item, that arm's N2 outcomes stay; otherwise it is regenerated too. By the counts in 1, B0 (0.42%) and B1 (0.54%)
   stay.
5. **Everything else is N2's:** threshold +10, the combined set (763 items, 475 parents), the pooled and stage-average
   estimators and the pass/fail/mixed rule (2a.1), arm choice (2a.3), bootstrap (2a.6, seed 20261223), computed with
   N2's committed script (nsdt_fv/n2/n2_report.py) on N2's outcomes with only the B6 rows replaced. N2's files stay
   unchanged in the repository.

## 3. Longer stream options (for N3)

| option | stages | training items per stage | test items per stage (non-trivial, whole + finer) | cost outside the GPU | F half-width (sim, cross-fit, k = 8) |
|---|---|---|---|---|---|
| C3 as run (reference) | 8 | 61-613 whole | 15-64 (C3's subset) | none | 3.3-3.5 (plug-in F at no forgetting: +2.7) |
| all whole test items, T = 8 | 8 | 61-613 whole | 15-136 | none | 3.3-3.5 |
| (b) finer obligations, T = 8 | 8 | 135-740 (whole + finer) | 27-184 | none (N1 done) | 2.4-2.7 (plug-in null +2.0) |
| (a) more windows, W = 4, T = 16 | 16 | about 67-370 | 12-68 | 8 new snapshots built and extracted | 2.4-2.6 (plug-in null +4.1) |
| (c) lean-mlir back in, on top of (b), T = 10 | 10 | (b), plus 600 per lean-mlir stage (sub-sample of about 10,000) | (b), plus 150 per lean-mlir stage (of about 2,500) | build and extract lean-mlir@w1, @w2 (CPU, at most 8 h) | **2.0-2.4** (plug-in null +2.1) |

Training items per stage for (b): 350, 144, 447, 637, 382, 135, 740, 370 (stages in stream order); non-trivial test
items per stage: 99, 34, 105, 184, 65, 27, 136, 113. Half-widths: 95%, cross-fitted F, 8 samples per cell, rho 0 to
0.6 and true F 0 to 7.5 points (sim).

Notes. (a) **More windows** on the four repositories (W = 4): twice the stages, half the items per stage; F averages
over more noisy columns, and the plug-in F's upward bias grows with the number of rows (sim: about +4 points at no
forgetting for T = 16 against +2.5 for T = 8). It needs 8 new snapshots (builds, extraction, finer extraction) on
the pod. (b) **Finer obligations** on the current 8 stages add test items to every stage except iris-lean (term-mode
proofs) and about 1,180 training items. (c) **lean-mlir back in** (W = 2, allowed by L6: it is a development
repository, dropped at C0 only because its build did not finish in 30 minutes): C1-prep's source scan estimates about
10,000 wake and 2,500 test theorems per window. Per plan 5.2 its windows end 2025-01-27 and 2025-12-01, so
lean-mlir@w1 enters after iris-lean@w1 and lean-mlir@w2 is the last stage. Its large test pools let one more column
be measured precisely, which is what brings the stage-averaged F under 2.5 points.

## 4. N3: forgetting on the longer stream

**Design (fixed):** option (c) on top of (b): T = 10 stages (C1's 8 plus lean-mlir@w1 and @w2), whole and finer
obligations. lean-mlir enters through the same pipeline as the other repositories (C1 extraction, C1-prep windows,
20% test split, L1 guard, N1 finer extraction) with two fixed sub-samples, seed 0: 600 training items and 150
non-trivial test items per lean-mlir stage (random.Random(0).sample over sorted eligible ids; whole and finer pooled).
**Fallback:** if lean-mlir@w1 and @w2 are not built and extracted within 8 CPU-hours on the pod, N3 runs option (b)
(T = 8) unchanged otherwise, and its reachable half-width is the one shown above for T = 8.

**Arm:** B2, curated context (the arm and mode of G2): sequential LoRA (C3's recipe), one stage at a time from the
previous stage's adapter. Retrieved context and B2c are optional extras, not part of the gate.

**Training per stage:** `train_whole` + `train_finer` of the stage (sets.json), plus the lean-mlir sub-samples.

**Evaluation:** every row t = 0..T on every stage j <= t + 1 with **8 samples in every cell** (C3 used 4 on retention
cells), on `test_whole` + `test_finer` of the stage (trivial strata reported only).

**Measures:** a(t, j) = pass@4 on samples 1-4 (as C3's retention cells), and the same on samples 5-8. The plan's F
is the mean over j < T of max_{j <= t <= T-1} a(t, j) - a(T, j).
- *Plug-in F* (the plan's formula on samples 1-4, as C3): reported; it takes a maximum over noisy cells and is biased
  upward, about +2.5 points (sim, T = 8 and T = 10) when nothing is forgotten.
- ***Cross-fitted F* (the gate estimator):** for each stage j, the row t* that maximises a(t, j) on samples 1-4 is
  chosen, and F_j = a(t*, j) - a(T, j) is read on samples 5-8. It estimates the plan's F without the max bias
  (sim mean at no forgetting: 0.0 points).
- Also reported: item-weighted F, own-stage difference a(j, j) - a(T, j), LA, FWD, ACC, BWT (plan section 7).

Interval: stage-stratified bootstrap over parent proofs, 10,000 resamples. **G2 passes if the cross-fitted F is at
least 5 points.** The plug-in F is reported with its simulated null bias; it does not decide.

**Size (A4)** (sim, rho 0 and 0.6):

| design | true F | plug-in F: mean / half-width / P(correct) | cross-fitted F: mean / half-width / P(correct) |
|---|---|---|---|
| T = 10 with lean-mlir (rho 0) | 0 | 2.2 / 1.9 / 1.00 | 0.0 / 2.1 / 1.00 |
| | 2.5 | 4.6 / 1.9 / 0.69 | 2.4 / 2.0 / 0.99 |
| | 5.0 | 7.1 / 2.0 / 0.98 | 4.9 / 2.1 / 0.46 |
| | 7.5 | 9.6 / 2.1 / 1.00 | 7.4 / 2.2 / 0.99 |
| T = 10 with lean-mlir (rho 0.6) | 0 / 2.5 / 5 / 7.5 | means 2.1 / 4.6 / 7.0 / 9.5 | means 0.1 / 2.4 / 4.9 / 7.5, half-width 2.0-2.4, P(correct) 1.00 / 0.99 / 0.46 / 0.98 |
| T = 8, option (b) (rho 0) | 0 | 2.0 / 2.2 / 1.00 | 0.1 / 2.5 / 1.00 |
| | 2.5 | 4.5 / 2.4 / 0.65 | 2.5 / 2.5 / 0.97 |
| | 5.0 | 6.9 / 2.4 / 0.95 | 5.0 / 2.6 / 0.48 |
| | 7.5 | 9.5 / 2.7 / 1.00 | 7.5 / 2.7 / 0.96 |
| C3 as run (4 samples on retention cells) | 0 / 2.5 / 5 / 7.5 | means 2.8 / 5.2 / 7.7 / 10.2, half-width 3.1-3.5, P(correct) 0.92 / 0.45 / 0.95 / 1.00 | (needs 8 samples) |

"P(correct)" is the probability that the rule (estimate >= 5 points) gives the right answer: fail at 0 and 2.5, pass
at 5 and 7.5; at exactly 5 any unbiased estimator passes half the time. The plug-in F passes in 31-35% of runs when the
true forgetting is 2.5 points: that is the upward bias the order asked about. C3's own F (1.9 points) lies below the
simulated plug-in mean at no forgetting (2.8), so C3 gives no sign of forgetting.

With lean-mlir (T = 10) the cross-fitted F has a 95% half-width of 2.0-2.4 points, so 0 and 5 are separated
(probability of the correct decision at a true F of 0 and 2.5: at least 0.97; at 7.5: at least 0.95; at exactly 5 the
decision is a coin flip by construction). Without lean-mlir (T = 8) the half-width is 2.4-2.7 points, at the target
in some scenarios and above it in others: the two lean-formal-reasoning-program stages have only 34 and 27 non-trivial
test items and F gives every stage the same weight; more samples per item help little (item difficulty, not sampling,
dominates; 4 against 8 samples changes the plug-in half-width by less than 0.3 points).

**GPU hours (A6)** (runs/N1/gpu_hours.json; B2 curated; trivial strata included; 8 samples in every cell): T = 10
with lean-mlir: frozen base row 4.5 h, adapter evaluations 10.6 h, training 3.3 h, **about 18 GPU-hours**; adding the
retrieved mode brings it to 33.5 h. Fallback T = 8: 12.5 h (10.4 h with C3's 4 samples on retention cells). The same
model gives 4.8 h for C3's B2 curated, which took 1.35 h (base row) + 1.9 h (evaluations) + 1.5 h (training).

## 4a. N3 amendments (order t-2026-12-24-nsdt-fv-n3-forgetting), committed before any N3 training

These amend section 4. They were written and committed before the first N3 training step and before any N3 model
output existed; the only inputs are C3's B2 outcomes (exported without text from the pod by `nsdt_fv/n3/n3_c3export.py`
into `runs/N3/sim/c3_b2_samples.jsonl.gz`), N2's committed outcomes and sets, and the simulation below. Nothing here was
chosen with knowledge of an N3 outcome. Base: main 21468c7 (N2 merged).

1. **Stream (T = 8, the section 4 fallback).** lean-mlir stays out (N2: not built within 8 CPU-hours). The stream is
   **not longer in stages than C3's**: the same 8 stages (two windows of capless-lean, lean-formal-reasoning-program,
   iris-lean, clean). What N3 adds over C3 is more items and more samples, not more stages: training on 3,171 items
   (2,043 whole + 1,128 finer, `train_whole` + `train_finer` of runs/N2/sets.json) against C3's 2,053 whole items (1.5
   times; "about twice" in the order is an overstatement of the item count); every non-trivial test item (763 gate items:
   475 whole + 288 finer, from 475 parent proofs) against C3's sample of 363 whole items; 8 samples in every cell
   against C3's 4 on retention cells. The trivial strata (121 items) are generated in every cell and reported only.
2. **Items and prompts.** N2's, unchanged: runs/N2/sets.json (sets, stages, seeded generation order) and N2's prep files
   (curated test prompts, check job fields, canary; sha256 in runs/N2/prep_files.sha256, verified by
   `nsdt_fv/n3/n3_prep.py` before use). Training file of stage t = the N2 training records of that stage (N2's B6 file
   split by stage). Rule L1: N2's guard (N1's text rule and the LeanHoldoutGuard, each with injected leaks; exact
   containment of held-out proofs; id and statement overlaps) is run **on every stage's training set separately**;
   the GPU queue refuses to start unless every stage passes (`~/n3/prep/guard.json`).
3. **Estimator (order, Do 1).** `nsdt_fv/n3/n3_sim.py` (seed 20261224; output runs/N3/sim/sim.json, sim.md) fits a
   cell model to C3's B2 curated cells (latent item logit with spread sigma, item x row churn tau, collapse probability c
   = all 8 samples one candidate; matched to P(all 8 pass | any pass) = 0.259 in 108 solved 8-sample cells,
   P(solved@4 at row t+1 | solved at t) = 0.807 and | not solved = 0.056 over 1,199 retention pairs; fit sigma 5.25,
   tau 0.25, c 0.05). The high-agreement scenario refits c to N2's B6 curated cells (P(all 8 | any) = 0.981 over 104
   solved items; one distinct candidate in 83.3% of 884 items): c = 0.98. It then simulates the N3 design (8 stages, the
   763 gate items and their 475 parents, rows j..8 per stage, two training seeds; 2,000 replicates in the main
   scenarios, 500 in the sensitivity ones: parent correlation rho 0.3/0.6, solve rates x1/x2, churn forced to tau 0.5
   and 1.0). Bias at no forgetting, points, mean of two seeds:

   | estimator | C3-B2 agreement | N2-B6 agreement | range over all scenarios |
   |---|---|---|---|
   | E1 plug-in (plan formula, samples 1-4) | +2.01 | +2.20 | +1.93 to +2.41 |
   | E2 cross-fit over samples (section 4: row chosen on samples 1-4, read on 5-8) | +0.15 | **+2.15** | +0.15 to +2.37 |
   | E3 cross-fit over parent proofs (below) | -0.01 | -0.01 | -0.07 to +0.03 |

   **E2's bias exceeds 0.5 points when the samples agree as N2's B6 did (+2.2 points, as large as the plug-in's), so E2
   is replaced. The gate estimator is E3, the cross-fit over parent proofs:** for each stage j < 8, a(t, j) is the mean
   over the stage's gate items of the unbiased pass@4 estimate from all 8 samples, 1 - C(8 - c, 4) / C(8, 4) with c the
   item's solved samples (the same estimand as the plan's pass@4, without discarding samples); the stage's parent
   proofs are split into two halves (a parent's whole item and its finer items stay together); on half A the row t* in
   j..7 with the highest a is chosen and F_j = a(t*, j) - a(8, j) is read on half B, and the other way round; the two
   readings are averaged with weights equal to the items of the half they are read on; this is averaged over 32 fixed
   splits (random.Random('20261224:<j>:<m>').shuffle of the sorted parent ids, m = 0..31). F = mean of F_j over j = 1..7
   (each stage the same weight, as the plan's F). A choice on one half cannot exploit the other half's noise, item
   churn or sample agreement, so the maximum's bias does not return. E3 in the simulation (mean of two seeds; 95%
   half-width = 1.96 x the replicate s.d.; decision rule of item 4):

   | true F (points) | C3-B2 agreement: bias / half-width (2 seeds; 1 seed) / P(pass, mixed, fail) | N2-B6 agreement: same |
   |---|---|---|
   | 0 | -0.01 / 1.11 (1.62) / (0.00, 0.00, 1.00) | -0.01 / 1.80 (2.54) / (0.00, 0.00, 1.00) |
   | 2.5 | -0.05 / 1.23 (1.65) / (0.00, 0.00, 1.00) | -0.01 / 1.78 (2.41) / (0.00, 0.05, 0.95) |
   | 5.0 | -0.04 / 1.48 (1.85) / (0.27, 0.40, 0.33) | +0.01 / 1.90 (2.55) / (0.27, 0.47, 0.27) |
   | 7.5 | -0.00 / 1.80 (2.06) / (0.99, 0.01, 0.00) | +0.05 / 2.15 (2.71) / (0.95, 0.04, 0.00) |

   Probability of the right decision (fail below 5, pass at or above 5): 1.00 at 0 in every scenario; 0.90-1.00 at 2.5;
   0.91-0.99 at 7.5; at exactly 5 a pass needs both seeds at or above 5 and happens in 25-32% of runs, with
   "mixed" in 37-49% (at the threshold an unbiased estimator cannot do better; "mixed" sends it to the humans). The
   95% half-width of the mean is 1.1-2.4 points over all scenarios (one seed: 1.5-3.1), below section 4's 2.4-2.7
   for the T = 8 fallback because all 8 samples enter every cell's pass@4 and two seeds are averaged.
4. **Two training seeds (order, Do 2).** B2 is trained twice from the frozen base, training seed 100 s + t for stage t
   of seed s = 1, 2 (C3 used t), generation seed 100 s + t for row t. **Both seeds run whatever the first shows.** The
   frozen base row (t = 0, generation seed 0 as C3) is the same model for both seeds and is generated once and shared;
   it enters no F estimator (F uses rows j..8 with j >= 1), only the base row of the matrix and FWD. **Gate on the mean
   of the two seeds' E3:** both seeds at or above 5 points: **pass**; both below 5: **fail**; one at or above 5 and the
   other below: **mixed**, the humans decide. (Both at or above 5 implies a mean at or above 5, both below implies a
   mean below, so the mean decides whenever the seeds agree.)
5. **Interval.** Bootstrap over parent proofs within stages, the same draw for both seeds, every row and every
   breakdown; 10,000 resamples, seed 20261224, percentile 95%; a parent keeps its half in every split. The report says
   whether the interval of the mean excludes 5 points and whether it excludes 0; an interval that includes 0 and 5 is
   reported as undecided, never as "no forgetting".
6. **Reported beside the gate (order, A4).** E1 (plug-in) with its simulated null bias (+1.9 to +2.4 points), E2,
   item-weighted E3 (stages weighted by their gate items), the own-stage difference a(j, j) - a(8, j) (unbiased pass@4),
   E3 on whole items only and on finer items only, F_j per stage, E3 without the items whose own ground truth fails the
   strict solved rule in N3's canary, and the trivial strata; LA, FWD (pass@8), ACC, BWT (pass@4); the accuracy matrix
   per seed (pass@8 and pass@4) and, per row, the share of items with one distinct candidate among their 8 samples.
7. **Solved, missing cells.** As N2 (section 2a item 5): pass, no sorry, standard axioms only (`#print axioms`). A
   sample without a candidate or an unchecked candidate is a failure; cells with fewer than 8 samples are listed with
   their cause and count as failures, and the effect of dropping them is shown.
8. **Recipe** (unchanged from C3's B2): LoRA r 32, alpha 64, dropout 0.05 on all layers, lr 1e-4, 2 epochs, batch 2 x 8,
   max length 5,120, no reasoning block (no_think), each stage from the previous stage's adapter; generation without
   reasoning, temperature 0.6, top-p 0.95, answer cap 6,144 (runs/C3/capcheck/cap.json), curated context only. Every
   unit visits its prompts in N2's seeded generation order (runs/N2/sets.json generation_order, restricted to the
   row's stages).
9. **GPU hours** (C3's measured rates on the same pod: base 1.67 s/sample, adapter rows 0.7 s/sample, training 94 min for
   2,053 items): base row 7,072 samples 3.3 h; per seed 36,040 row samples 7.0 h and training about 2.4 h; **about 22
   GPU-hours** for both seeds.

## 5. Order of work

1. N2 (about 18 GPU-hours) on the sets of section 2; report G1 on all kinds.
2. lean-mlir preparation (CPU only, at most 8 h): build both window snapshots, extract, finer-extract, guard; freeze the
   N3 sets with their sha256 before any N3 training.
3. N3 (about 18 GPU-hours with lean-mlir, curated only; 12.5 h on the T = 8 fallback).

## 6. Assumptions (marked ASSUMPTION in n1_sizes.py)

1. Per-item pass@8 outcomes of B6 and the frozen arm follow a Gaussian copula with C3's correlation (phi 0.41 on the
   160 G1 obligations), and the same correlation holds for finer items.
2. Items of one parent proof share a latent difficulty with intra-class correlation rho; rho is not measured before
   N2 (0, 0.3 and 0.6 shown). The analysis itself uses a parent-cluster bootstrap, so its intervals do not rely on rho.
3. Finer items' frozen solve rate is unknown before N2; 7.5%, 20% and 35% are shown.
4. F's item model is fitted to C3's B2 curated cells (logit-normal item effects, no extra row churn fitted), with C3's
   stage difficulties; forgetting is a common logit drop at the last row whose mean effect over stages is the true F;
   no learning after a stage's own row. A sensitivity run with every stage 15 points easier is in tables.md.
5. lean-mlir: 150 test items per stage with the median C3 stage difficulty; 600 training items per stage. Its counts
   come from C1-prep's source scan, not from an extraction.
6. GPU rates are C3's measured seconds per sample and per training example-epoch on the same pod; finer training
   examples are costed as whole ones (they are shorter, so this overestimates).

## 7. N4 step A: development repositories beyond plan 5.1 (order t-2026-12-26-nsdt-fv-n4a-repo-scan)

**Decided by andy on 2026-12-26; Ben can override.** N3 found no measurable forgetting (mean F +0.1 points [-1.6, +1.5]) on a
stream that could hardly show it: the same four repositories recur, stages are small and the stage-specific gain was about
4-5 points of pass@8 (own stage 13-15 after training against 8.5-9.7 on stages not yet trained). Plan 5.1 takes the
development repositories from VeriSoftBench's 23 only. For the forgetting test (N4) this is changed:

1. **New development repositories, outside the 23.** The forgetting stream of N4 is built from the repositories listed as
   viable in reports/N4A.md (runs/N4A/candidates.md), chosen by a fixed rule: a window of at least 300 obligations (source
   scan x extraction yield measured on the pod), a build within 2 hours on the pod (measured), a working extractor (the
   Appendix A fallback extractor, ported to Lean v4.36-v4.38 in n4a/fallback_extract_n4a.lean; ntp-toolkit does not build
   on those toolchains), and a license that allows our use. The N4A scan found 15 viable repositories in 10 areas (runs/N4A/candidates.md). **Proposed N4 development set (10):**
   cedar-spec (authorization-language verification), LNSym (Arm ISA), z-lean (cryptographic IOPs), Foundation (mathematical
   logic), lean4lean (type theory), cslib (CS theory), raft-lean-squad (distributed protocols), EquiVM (smart contracts),
   PhysLean/physlib (physics), FLT (number theory). **Reserves** (viable, not in the proposed stream): aeneas, carleson,
   con-nf, lean-regex, SampCert. Caveats carried into N4: raft-lean-squad's proofs come largely from an AI agent workflow and
   EquiVM's declarations largely from a generation pipeline; LNSym's last window is mostly older than Qwen3 (L5 share 0.28).
2. **Independence from the 23 and the plan's test material.** No N4 repository depends on one of the 23 (lake manifests at
   HEAD and at every window end), is a fork of one (GitHub metadata), or has a file copied from one: every declaration key (qualified name + statement
   hash) that also occurs in C1-prep's committed histories of the 23 is checked by file path hash, and a repository is
   excluded if such a key sits in a file with the same path as the 23's file, or if it shares keys in bulk (leansat 354
   and batteries 28 were rejected). In N4A no kept repository has a shared key in a same-path file: cslib (1 key, VCV-io)
   and LNSym (3 keys, lean-mlir, no longer live at HEAD) share keys only in files with different paths; those 4 keys are
   removed from the stream when step B extracts it. aeneas is used under backends/lean only (its
   tests/ hold a Curve25519 test, plan 5.5 material); no repository contains miniF2F or VeriBench-FTP material by path or
   manifest. The 23 stay as in 5.1: the four development repositories (clean, iris-lean, lean-formal-reasoning-program,
   capless-lean) and the held-out rest, untouched.
3. **Windows.** Plan 5.2 with a name-level definition of 'new' (a declaration name live at the window end and absent at
   the previous cut), windows cut greedily at >= 300 new names, the last K windows of each repository; the stream orders
   them by end date and separates neighbours from the same repository (n4a/stream.py, runs/N4A/stream.md). There is no
   benchmark pin outside the 23: c* := the commit at the scan (runs/N4A/scan/<repo>.json 'head').
4. **L5.** Every stage reports the share of its new names first committed after Qwen3's release (2025-04-29).
5. **Learning gain before forgetting.** A stream is used for the forgetting gate only if the pilot (step B) shows an
   own-stage gain of at least 10 points of pass@4 (a(j,j) - a(j-1,j)) on its stages: with half of the gain lost by the end,
   that is a true F of about 5 points, which E3 (section 4a) detects with power >= 0.99 at 60 or more test items per stage,
   8 samples and two seeds (n4a/gain_sim.py, runs/N4A/gain). Below that, a null result says little about stability.
6. **No full run before andy says go.** Step B is a CPU-prepared, GPU pilot of one or two stages (reports/N4A.md).

## 7a. N4 step B: the pilot (order t-2026-12-26-nsdt-fv-n4b-pilot), committed before any N4B training or generation

Approved by andy on 2026-12-26 as a small GPU pilot (at most 8 GPU-hours); everything stops after it until andy decides on
the full stream. Written and committed after the CPU preparation (extraction, checker canary, baseline tactic run, leak
guard) and before the first training step and the first generation of N4B: no N4B model output existed. Base: e4b9924
(N4A revision 2; N4A not yet merged into main).

1. **Items.** Two stages of section 7's stream, each the last name-level window of its repository (nsdt_fv/n4b/n4b_members.py
   from N4A's committed histories; plan 5.2's split, the last 20% of the window's new names by entry date are test):
   lean4lean@d0d21c1f (2026-08-29..2026-12-14, 18 commits, 352 new names: 282 wake / 70 test) and FLT@86225c8a
   (2026-07-06..2026-12-21, 82 commits, 423: 338 / 85). Extraction (n4b/n4b_extract.py, on the pod at the window end
   commits): the window scanner locates each name, C2's parser (c2_extract) cuts statement, proof and file prefix, and the
   plan's Appendix A fallback extractor (N4A's port) confirms a Lean theorem and gives its project dependencies (C2's
   curated context). Result: every member extracted, none dropped: lean4lean 352 (282 wake / 70 test), FLT 423 (338 / 85) (runs/N4B/pre/extract.json, item ids as hashes). Whole-proof items only: the finer obligations of N1 come from the ntp-toolkit
   extraction, which does not build on these toolchains (N4A); a parent proof is therefore one item. **Shared keys:** step A
   found none in these two repositories (runs/N4A/scan/{lean4lean,FLT}.json: vsb_key_overlap_total 0; the 4 keys step A
   named are in LNSym and cslib), so nothing is removed. **Trivial** test items (closed by the plan's baseline tactic list
   within 30 s, N2's checker) are set apart as a stratum, generated in every row and reported only; test items whose
   ground-truth proof is identical to a training proof are excluded (C3's rule). **Gate items: lean4lean 69 (1 excluded, identical proof; 0 trivial), FLT 78 (7 trivial).** Frozen in
   runs/N4B/sets_public.json (item hashes, sets, generation order; sha256 of the pod's sets.json in that file).
2. **Model and recipe.** Qwen3-1.7B, arm B2 (sequential LoRA, curated context), N3's recipe (section 4a item 8)
   unchanged: c3_train.py (r 32, alpha 64, dropout 0.05, all layers, lr 1e-4, 2 epochs, batch 2 x 8, max length 5,120,
   no_think; second stage from the first stage's adapter); training records built as N2/N3's (both prompt variants,
   c3_train.py draws one per example; L1-redacted prefixes; test declarations by statement only); generation with
   c3_gen.py in N3's single-request mode without reasoning (temperature 0.6, top-p 0.95, answer cap ~/c3/cap.json), 8
   samples, curated context, every test item of both stages in every row, in one seeded order (seed 20261226).
3. **Orders.** Order 1: lean4lean, then FLT (training seed 1: 101, 102; generation seeds 101, 102). Order 2: FLT, then
   lean4lean (training seed 2: 201, 202; generation seeds 201, 202). The frozen base row (generation seed 0) is generated
   once on both test sets. Rows: base; per order r1 (after the first stage) and r2 (after the second). The first stage of
   an order also teaches the answer format, so only the second stage's gain belongs to the stage; the two orders give one
   such gain for each repository.
4. **Measures.** Solved sample (**item rule**): checker pass, no sorry warning, and no axiom beyond the standard three
   (propext, Classical.choice, Quot.sound) and those the item's own passing ground truth uses; no candidate, unchecked or
   missing = failure. Reason, from the CPU canary (before any model output): lean4lean declares axioms and has sorried
   lemmas, so 183 of its 282 wake and 21 of its 70 test ground truths (20 of its 69 gate items) pass the checker but use
   further axioms (sorryAx or the repository's own axioms) and are unsolvable under N2/N3's strict rule; FLT's 423 ground truths all meet the
   strict rule, so for FLT the two rules coincide. N2/N3's strict rule is reported beside (report_strict.json), and the
   main figure without the gate items whose ground truth fails the strict rule. Canary (runs/N4B/pre/canary.json): 769
   of 775 ground truths pass the checker; the 6 that do not (4 lean4lean test, 2 wake) fail with 'unexpected end of
   input' where C2's parser cut the proof short (the statement is intact; these items stay in the gate with the standard
   axioms only); the sorry, done and fresh-axiom negatives never meet the rule (36 of 36); the helper-lemma variant of the
   ground truth passes wherever the ground truth passes (11 of 12; the 12th is one of the 6 cut proofs); baseline
   canaries: the true statement closed, the false one not, in both stages. a(row, stage) = mean over the stage's gate items of the unbiased pass@4 from 8 samples,
   1 - C(8 - c, 4) / C(8, 4). **Main figure:** the second stage's gain over the row just before it,
   G_FLT = a(order 1 r2, FLT) - a(order 1 r1, FLT) and G_lean4lean = a(order 2 r2, lean4lean) - a(order 2 r1, lean4lean),
   and their mean G; 95% percentile interval, bootstrap over parent proofs (= items) within stage, the same draw for every
   row, 10,000 resamples, seed 20261226 (nsdt_fv/n4b/n4b_report.py). **Beside it:** own stage against the frozen base in
   pass@8 (andy's measure) and pass@4, for each order; the first stage's gain (base -> r1); per row the share of items
   with one distinct candidate among their 8 samples and the share of samples without a checkable theorem; the main figure
   without the items whose ground truth fails the strict rule; the trivial stratum. **The first stage's score after the
   second** (r2 minus r1 on the first stage) is reported and marked as no evidence about forgetting (one step, one seed).
5. **Reading rule (fixed here).** "Enough" if the 95% interval of the mean G lies entirely above 10 points; "too little" if
   it lies entirely below 10; otherwise "undecided". The report gives the figure and what a full stream could then detect
   (step A's simulation, n4a/gain_sim.py, T = 10 and 60 test items per stage, at the point estimate and at both interval
   ends, shares lost r = 1, 0.5, 0.25). A narrow or undecided result is not a go.
6. **Cost.** GPU-hours of the full stream of step A (10 stages, two seeds, N3's design: base row, then per seed train
   stage t and evaluate every stage j <= t + 1, 8 samples), and of the stream without raft-lean-squad and EquiVM, from the
   pilot's measured unit times (s per sample for the base and adapter rows, s per training item). An 8B cost sketch
   (GPU type, hours, today's rental price with its source; nothing rented) only if the reading is "too little" or
   "undecided".
7. **Limits of scope.** No held-out repository, no other model or arm, no full stream, no paid call; no source or proof text
   of the two repositories in this repository (item ids appear only as sha256 prefixes).


## 7b. N4 step C: the pilot again with Qwen3-8B on a rented GPU (order t-2026-12-26-nsdt-fv-n4c-pilot-8b), committed before any 8B training or generation

Approved by andy on 2026-12-26; andy rents and pays for the GPU (one A100 80GB on Runpod, on demand, about $2 an hour,
idle or not) and alone can stop or delete it. Written after the bundle and the dry run (item 4) and before the rented
pod existed: no 8B model output existed. Question: does an 8B model learn about 10 points of pass@4 per new repository,
where Qwen3-1.7B learned 1.3 (N4B: mean G +1.3)?

1. **What stays as 7a, unchanged.** Items, sets and generation order (runs/N4B/pod/sets_public.json, sha256 209a58ae...;
   gen_order.jsonl.gz de31a906...; sets.json 06d7a676...), the training files (train_lean4lean.jsonl.gz ce2f4a78...,
   train_FLT.jsonl.gz 986a4cdc...), prompts, curated context, the LoRA recipe (r 32, alpha 64, dropout 0.05, all layers,
   lr 1e-4, 2 epochs, batch 2 x 8, max length 5,120, no_think, second stage from the first stage's adapter), the seeds
   (order 1: 101/102, order 2: 201/202, base row 0; generation order seed 20261226), the generation settings (N3's
   single-request mode without reasoning, temperature 0.6, top-p 0.95, answer cap 6,144 from ~/c3/cap.json, 8 samples,
   max prompt 4,096 tokens, vLLM bf16, gpu_mem_util 0.90, max_num_seqs 128), the checker and the item solved rule (N4B's
   n2_check.py and n3_units.py on Ilya's pod, unchanged; strict rule beside), the measures, the bootstrap (over items within
   stage, same draw for every row, 10,000 resamples, seed 20261226) and the **reading rule**: "enough" if the 95% interval
   of the mean G lies entirely above 10 points, "too little" if entirely below, otherwise "undecided"; a narrow, partial
   or undecided result is not a go. No tuning.
2. **What changes.** (a) The model: Qwen/Qwen3-8B (the Hub revision is logged by the setup script; no token used).
   (b) The GPU: one rented A100 80GB instead of Ilya's RTX 3090; the checks stay on Ilya's pod. (c) Paths and the unit
   prefix qwen3-8b. (d) The run order (item 3). (e) N4B's fallback stays allowed: a training unit that fails with CUDA
   out of memory at batch 2 x 8 is rerun once at batch 1 x 16 (same effective batch), recorded in the unit's config.
   Nothing else. Code: nsdt_fv/n4c/n4c_queue.sh is n4b/n4b_queue.sh with these changes only (model, paths and lib dir as
   parameters, bundle check instead of the pod-local sets/guard check, which the bundle inputs already carry, run order,
   first start/last end in unit_times.json); the generation and training code is N4B's pod copy, byte for byte (c3_gen.py
   = the blob of nsdt_fv/c3/c3_gen.py at 7fa034a; c3_train.py, c2_lib.py, c2_extract.py = main), checked by
   nsdt_fv/n4c/bundle_inputs.sha256. Acceptance check: a diff of each 8B unit config against N4B's
   (runs/N4B/pod/gen_cfg) differs only in model, paths, lib_dir and an allowed batch change (tests/test_N4C.py).
3. **Run order on the rented pod.** Order 1 (train lean4lean, row r1, train FLT, row r2), order 2 (train FLT, r1, train
   lean4lean, r2), then the frozen base row last, so that a stop at the time limit keeps the main figure (which needs
   only the four adapter rows). Sequential, one unit at a time. Only setup, training and generation run there.
4. **Bundle and dry run (done before this commit).** N4B's files on Ilya's pod were intact (91 of 91 prep/stream
   checksums match runs/N4B/pod_outputs.sha256). One bundle (nsdt_fv/n4c/n4c_bundle.sh on the pod): code, cap, prompts,
   training files, the pinned package versions of the venv N4B ran in (requirements_n4c.lock, pip freeze: torch 2.14.0,
   vLLM 0.35.0, transformers 5.25.1, peft 0.22.0; CUDA 13 wheels, so the rented pod's driver must report CUDA >= 13.0),
   the setup script (n4c_setup.sh: checksums, driver check, Python 3.12 venv from the lock and a diff against it, model
   download, smoke test) and the queue, with SHA256SUMS. The dry run (n4c_dryrun.sh) unpacked the bundle on Ilya's pod,
   checked it and ran the unchanged queue with Qwen3-1.7B on the first 4 prompts of gen_order.jsonl.gz and the first
   8 records of each training file (2026-12-26 20:52-21:11Z): all 9 units (4 training, 5 rows, in 7b's order) ended rc 0,
   every row with missing=0 (8 samples per prompt), the adapter merge and cleanup worked, and each unit config differs
   from N4B's only in paths. The first dry row also went through the copy path (n4c_sync.sh: tar, per-file checksums on
   pop-os and on Ilya's pod) and N4B's checker on Ilya's pod (31 candidates, check complete, no worker error). The dry
   outputs are not pilot results and are not used. Bundle: ~/n4c/bundle.tgz, sha256 276e7cfa...; its SHA256SUMS sha256
   c2a13ba9....
5. **The 12-hour rule.** At most 12 hours of the rented pod, counted from the first login, setup and idle time included.
   After the first training unit and the first row, the total is projected from the measured times; if it exceeds 12
   hours, the running unit finishes, the queue stops, and the worker blocks with the figures. A watcher on pop-os
   (n4c_watch.sh, one check a minute) logs GPU use, copies each finished unit off (n4c_sync.sh, checksums on both
   sides), wakes the worker when a unit ends or fails or the GPU is idle for 10 minutes, and writes queue.stop at
   10.5 hours as a guard. When the GPU work is done, or stuck (nothing running and no fix within 30 minutes): all samples,
   adapters, logs and configs are copied off and their checksums compared on both sides; then the worker posts in the
   Work group, tagging glicerico, that the pod can be deleted (or what is stuck), and blocks with the same words.
6. **Checks** run on Ilya's pod with N4B's checker as each row arrives (n4c_checkloop.sh), so a fault shows while the
   rented pod is up. Every row must have all 8 samples per item; an unchecked sample counts as a failure, is listed, and
   is bounded as in N4B (n4b_unchecked.py's upper bound).
7. **Beside the main figure** (all as 7a item 4, each beside the 1.7B figure from runs/N4B): own stage against the frozen
   base (pass@8 and pass@4), the first stage's gain, distinct-candidate and no-theorem shares, the main figure without
   the strict-rule gate items, the trivial stratum, the first stage after the second. **8B minus 1.7B** differences are
   paired by item (same items, same bootstrap draw), with 95% intervals, and marked secondary. **Transfer before own
   training:** per repository, the gain over the frozen base after training only on the other repository (FLT:
   a(order 1 r1) - a(base); lean4lean: a(order 2 r1) - a(base)), beside the gain after its own stage (r2 - base) and the
   share of the second that the first already gives. If the base row is lost to the time limit, these are reported as
   missing, not estimated.
8. **Cost.** The full 8B stream of step A (and without raft-lean-squad and EquiVM) in GPU-hours and dollars at the rented
   price, from the measured 8B unit times (as 7a item 6), and what it could detect at the measured gain (n4a/gain_sim.py,
   as 7a item 5). The pod log: first login, each unit's start and end, last use, idle time, total hours against 12,
   estimated cost.
9. **Limits of scope.** No full stream, no other model, no held-out VeriSoftBench repository, no other paid use; no token
   or key on the rented pod; its address stays out of the repository; no source or proof text of the repositories here.

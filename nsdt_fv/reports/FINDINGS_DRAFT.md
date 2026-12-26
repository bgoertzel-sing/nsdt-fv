# What C2 to N3 found (draft)

Status: draft, until the next step is known. Readers: Ben and andy. Sources are named in brackets; `findings_figures.md`, written by `findings_check.py`, matches the figures to them.

Neither gate was passed, and neither result settles the question behind it. **G1** asked whether training on a project's proofs lets the model solve at least 10 points more held-out obligations than the best untrained arm. As measured, the gain was +6.2 points pooled (95% interval +4.0 to +8.5) and +7.0 as a stage average (+4.4 to +9.9), below 10. But the trained model's eight attempts per item were almost always the same attempt, because of a sampling fault, so its gain is probably understated and G1 is open. **G2** asked whether training stage by stage forgets at least 5 points. Measured forgetting was +0.1 points (−1.6 to +1.5). That excludes 5 points or more on this stream, but the stream was a weak test: the same repositories come back, the stages are small, and only three of the seven scored stages show a clear gain when trained. It is not evidence that sequential training doesn't forget.

## 1. The question and what was run

The plan proposes "dreaming" as a way to keep a prover up to date with a changing Lean project without joint retraining. Two gates come first. G1 checks that there is something to learn: joint training (arm B6) must beat the better of two frozen arms, B0 (curated context) and B1 (retrieved context). G2 checks that there is something to repair: sequential fine-tuning (arm B2) must forget. All training here used the repositories' own human proofs.

| step | what it did | outcome |
|---|---|---|
| C1 | built four Lean repositories at two points in their history: a stream of 8 stages | 2,068 training and 523 test obligations |
| C2 | compared three small bases, frozen | G1 undecided, no model trained; Qwen3-1.7B solved most (12 of 160) |
| C3 | G1 on 160 obligations; G2 on 363 | both below threshold, wide intervals |
| N1 | cut proofs into finer steps and fixed the design of N2 and N3 | 288 non-trivial finer test items |
| N2 | G1 again, on 763 items (475 whole proofs, 288 finer steps) | below threshold, with the sampling fault |
| N3 | G2 again, on the same 763 items, two training seeds | below threshold |

[C1.md, C2.md, C3.md, N1.md, N2.md, N3.md]

An item is solved if Lean accepts at least one of k attempts: "pass@8" is eight attempts, "pass@4" four. The two are never compared with each other below.

## 2. Gate G1: does training on the project help enough?

**C3.** B6 beat the best frozen arm by +6.2 points of pass@8 as a stage average (−0.6 to +12.3) and by +7.5 pooled (+2.5 to +12.5). Both are below 10, and both intervals include 10. [runs/C3/g1/c2_report.json]

**N2.** With 763 items the intervals narrowed and both estimates stayed below 10: +6.2 pooled (+4.0 to +8.5) and +7.0 as a stage average (+4.4 to +9.9). Whole proofs carried the gain, +9.1 pooled (+6.3 to +11.8). Finer steps hardly moved, +1.4 (−1.4 to +4.5). [runs/N2/report.json]

**The sampling fault.** In the mode used for G1, the model first reasons and then writes its answer in a second request. Every second request used the same random seed (`c3/c3_gen.py`, `sp2`). Attempts whose reasoning is identical therefore get near-identical answers. This cause is read from the code; the reasoning texts are not in the repository. The repetition itself is measured: the frozen model's attempts mostly differ, the trained model's mostly don't. A trained model is not repetitive by nature: N3's final models, sampled in one request, gave a single distinct answer on only 209 and 195 of the same 884 items.

| N2 arm (curated context) | items with one distinct answer in 8 | pass@1, pooled | pass@8, pooled |
|---|---|---|---|
| B0, frozen | 137 of 884 | 0.72% | 3.93% |
| B6, trained | 736 of 884 | 9.96% | 10.09% |

[findings_samples.json; the first column counts all items, the others the 763 gate items]

Seven further attempts added 3.2 points for the frozen model and 0.1 for the trained one. The gate thus compared eight real attempts with roughly one. Truly separate attempts would be expected to solve more items, so the bias runs against the trained model. Its size is unknown until B6's answers are regenerated. The split between whole proofs and finer steps comes from the same samples and is equally provisional. C3's G1 used the same mode and shows the same sign (118 distinct answers checked for B6, 662 for B0), but its per-sample outcomes are not in the repository, so there it is an inference.

**Other limits.** One base model, one training seed, low solve rates (3.93% frozen and 10.09% trained, pooled pass@8).

## 3. Gate G2: does sequential training forget?

Forgetting F is the drop from the best earlier model on a stage to the final model on it, averaged over the seven stages before the last.

**C3.** F was 1.9 points of pass@4 (−0.4 to +7.5): below 5, but 5 was not excluded. [runs/C3/run/c3_report.json]

**N3.** With all 763 items, eight samples in every cell and two training seeds, F was +0.1 (−1.6 to +1.5). The seeds gave +0.9 (−1.4 to +3.0) and −0.7 (−2.8 to +1.1). N3 generated without a reasoning step, in one request, so the fault above does not touch it. [runs/N3/report.json]

**Why the estimator changed.** The plan's formula takes the best of several noisy scores and subtracts the last. The best of several noisy scores is too high on average, so the formula reports forgetting where there is none: +1.9 to +2.4 points in simulation. N3 instead picks the best model on half of the proofs and reads the drop on the other half, then swaps. In simulation that is off by less than 0.1 points when nothing is forgotten. The change was committed before N3's training. [docs/N_PLAN.md, section 4a]

**Stage 7 is a structural zero.** No model solved any gate item of iris-lean's second window, so its forgetting is 0 by construction, and it pulls the average towards zero. Over the other six stages the same estimate would be 7/6 as large, still about 0.1. [runs/N3/report.json]

**Checker failures.** In C3, 52 candidate proofs crashed the Lean checker and seven file prefixes were stopped by a memory guard, leaving 205 candidates unchecked. All counted as failures. Counting every one as a success raises F only from 1.9 to 2.6 points. None were in G1. In N3 every candidate was checked. [C3.md, runs/C3/run/crash_sensitivity.json, N3.md]

## 4. Why forgetting could not be shown at this scale

**Two statements to keep apart.** On this stream, with this model and recipe, average forgetting of 5 points or more is excluded. Whether sequential training forgets in general was only weakly tested.

**Little was learned that could be lost.** These figures use the same measure as F: pass@4 estimated from eight samples, mean of stages 1 to 7, mean of two seeds.

| model | solve rate | gain over the frozen base |
|---|---|---|
| frozen base | 3.4% | |
| just before training on the stage | 7.6% | |
| right after training on the stage | 13.7% | +10.3 (+7.9 to +13.0) |
| after the last stage | 15.8% | +12.3 (+9.8 to +15.1) |

[findings_learned.json]

Training on a stage itself added +6.1 points (+3.7 to +8.3) over the model just before it. An average loss of 5 points would mean losing 82% of that, or 36% of everything the model could solve right after training. The threshold was therefore demanding for what was there to lose.

The gain is also uneven:

| stage | just before | right after | at the end |
|---|---|---|---|
| 1 capless-lean, window 1 | 7.8 | 19.6 | 25.2 |
| 2 lean-formal-reasoning-program, window 1 | 5.3 | 1.4 | 2.2 |
| 3 iris-lean, window 1 | 2.6 | 28.7 | 30.9 |
| 4 clean, window 1 | 2.7 | 2.7 | 4.6 |
| 5 capless-lean, window 2 | 25.9 | 37.7 | 43.0 |
| 6 lean-formal-reasoning-program, window 2 | 9.2 | 6.1 | 4.6 |
| 7 iris-lean, window 2 | 0.0 | 0.0 | 0.0 |

Only stages 1, 3 and 5 rose clearly when trained. The other four had almost nothing new to forget, yet carry four sevenths of the average. Single-stage values have no intervals and should not be read one by one.

**The stream rehearses itself.** Four repositories appear twice each, so a later stage often retrains material like an earlier one. Scores on earlier stages rose by 2.0 points (0.6 to 3.5) between their own training and the end, which fits rehearsal, though N3 cannot separate that from general improvement. The plan intended this recurrence as realistic; it also makes forgetting harder to see.

**The stages are small and few.** Training sets run from 135 to 740 items per stage, and only seven stages can be scored for forgetting. [runs/N2/sets.json]

## 5. What this does and doesn't say about dreaming

Dreaming was never tested on Lean. No dream was generated, filtered or trained on in C2 to N3, so nothing here counts for or against it, and none of the plan's claims C1 to C5 has been tested.

What the results do bear on is the case for testing it. G1, once measured properly, says whether there is enough to learn at 1.7B parameters. G2 says that on this stream there is no loss of 5 points for dreaming to repair. The plan foresaw this: it notes that large pretrained models may resist forgetting, citing work on robot policies [plan reference 21], and names the fallbacks (smaller adapter, longer stream, or reframing around the cost of adaptation).

## 6. What a fair test would need

1. **G1 measured again with independent attempts.** Give each answer its own seed, and refuse a run whose attempts are mostly identical. The adapter need not be retrained if it is still stored; N2's B6 evaluation took 49 and 56 GPU-minutes for its two context modes. [N2.md]
2. **Something to lose.** Require a clear gain on a stage before scoring its forgetting, and fix that rule before training.
3. **Stages that don't rehearse each other.** Repositories that do not come back, or a separate score for those that do not.
4. **More and larger stages.** N2 did not get lean-mlir built: the rest was projected at about 69 CPU-hours against 8 allowed. [N2.md]
5. **A positive control.** One run set up so that it should forget, such as a much higher learning rate, to show the measurement can see forgetting on Lean.
6. **A threshold tied to what was learned**, for example a share of the gain, beside the 5 points. This would be a change to the plan, for Ben to decide.

**Options for the paper (a proposal for Ben and andy, not a finding).** (a) Repeat G1 first and decide after it. (b) Build a stream that can show forgetting, as above, and keep the plan's framing. (c) Use the plan's own fallback and reframe around the cost and speed of adaptation. I would do (a) first: it is the cheapest, and both other options depend on its answer.

## 7. What was changed from the plan

The thresholds, 10 and 5 points, were never changed.

| changed | from | to | reason |
|---|---|---|---|
| repositories | five, ten stages | four, eight stages | lean-mlir did not build within the plan's 30-minute limit (C0); N2 tried again and stopped after 3.9 CPU-hours, when the rest was projected far beyond the 8 allowed |
| shortlist | iris-lean, loom, veil, clean, capless-lean | loom and veil replaced by lean-mlir and lean-formal-reasoning-program | the shortlist failed the plan's own selection rule |
| obligations | all new theorems | those proved by `sorry` left out | they have no proof to learn or check against |
| bases for G1 | three | Qwen3-1.7B only | it solved most in C2; part of that lead was the answer limit, which hit the other two harder |
| G1 items | whole obligations | whole plus finer steps (N2) | the plan's second fallback; the first, an 8B base, was not tried |
| trivial items | in the score | reported apart (N2, N3) | simple tactics close them |
| G1 estimator | stage average (C3) | pooled, with the stage average beside it (N2) | narrower interval; both had to reach 10 |
| solved rule | Lean accepts, no `sorry` | also standard axioms only (N2, N3) | excludes proofs that lean on extra axioms |
| G2 estimator | best earlier score minus last | cross-fitted over proofs (N3) | the plan's formula is biased upwards |
| G2 runs | one | mean of two training seeds (N3) | to see variation between trainings |
| arms in N3 | B2 and the smaller-adapter B2c | B2 only, curated context | the gate is defined on B2 |

[C0.md, C1prep.md, ISSUES.md, C2.md, C3.md, N2.md, docs/N_PLAN.md]

## 8. Where the reports disagree

1. **G1's verdict.** N2.md says G1 fails. This draft says it is below the threshold as measured and open, because of the sampling fault, which neither C3.md nor N2.md mentions.
2. **What B6 is.** N2.md calls it "dream-trained". It was fine-tuned on human proofs and pieces of them.
3. **Agreement between samples.** N_PLAN 4a and N3.md treat B6's identical samples (83% of items) as model behaviour. They come from the fault. The estimator chosen there had no bias in either scenario, so N3's result stands.
4. **Precision of N3.** N2.md expected a half-width of about 2.8 points; N3 observed about 1.6. N2's forecast used another estimator and a different simulation.
5. **The frozen model's rate.** Stage-average pass@8 is 4.2% in N2 and 5.0% in N3. N2 lets it reason first and N3 does not, so N2's and N3's levels should not be compared.
6. **What counts as solved.** C3 did not check axioms; N2 and N3 did. C3's levels may be slightly generous.
7. **Size of the training set.** N3's order says about twice C3's; it is 1.5 times (3,171 against 2,053). N3.md already corrects this.

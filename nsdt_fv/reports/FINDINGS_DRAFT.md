# What C2 to N4B found

Status: the current account for goal 2026-11-27-nsdt-fv as of 2026-12-26, including N2fix and N4B. It replaces the earlier version of this file. Readers: Ben and andy. Sources are named in brackets. `findings_figures.md`, written by `findings_check.py`, matches every figure to its source.

**G1 passes, G2 fails, and the pilot found too little learned per stage.** G1 asked whether joint training on the projects' own proofs (arm B6) solves at least 10 points more held-out obligations than the best frozen arm. Measured with independent attempts (N2fix), B6 minus B0 is +13.2 points of pass@8 pooled (+10.6 to +16.1) and +15.5 as a stage average (+12.3 to +19.5). Both intervals lie above the threshold of 10. G2 asked whether sequential training forgets at least 5 points. N3 measured +0.1 points (−1.6 to +1.5), so G2 fails. The pilot on two new repositories (N4B) found that a new stage adds only +1.3 points of pass@4 (−0.2 to +3.0) over the model just before it, far below the roughly 10 points that a forgetting test on a longer stream would need. G1's pass rests on one training seed and one model, and it does not show that the model learned each project: in the pilot, most of what training on one repository gave was already there after training on the other. G2's failure does not show that sequential training doesn't forget: the stream offered little to forget, and in C3 the smaller adapter B2c lost 3.5 points (+1.6 to +7.1).

## 1. The question and what was run

The plan proposes "dreaming" as a way to keep a prover up to date with a changing Lean project without joint retraining. Two gates come first. G1 checks that there is something to learn: joint training (B6) must beat the better of two frozen arms, B0 (curated context) and B1 (retrieved context). G2 checks that there is something to repair: sequential fine-tuning (B2) must forget. All training here used the repositories' own human proofs; no arm was trained on dreams.

| step | what it did | outcome |
|---|---|---|
| C1 | built four Lean repositories at two points in their history: a stream of 8 stages | 2,068 training and 523 test obligations |
| C2 | compared three small bases, frozen | Qwen3-1.7B solved most (12 of 160) |
| C3 | G1 on 160 obligations; G2 on 363 | both below threshold, wide intervals; B6 hit by the seed fault |
| N1 | cut proofs into finer steps and fixed the design of N2 and N3 | 288 non-trivial finer test items |
| N2 | G1 again, on 763 items (475 whole proofs, 288 finer steps) | below threshold; B6 hit by the seed fault |
| N2fix | N2's B6 regenerated with one seed per attempt, everything else N2's | G1 passes |
| N3 | G2 again, on the same 763 items, two training seeds | G2 fails |
| N4A | searched for Lean repositories outside the benchmark for a longer stream | 15 viable repositories in 10 different areas |
| N4B | two of them, lean4lean and FLT, to measure the gain per stage | too little |

[C1.md, C2.md, C3.md, N1.md, N2.md, N2fix.md, N3.md, N4A.md, N4B.md]

An item is solved if Lean accepts at least one of k attempts: "pass@8" is eight attempts, "pass@4" four. The two are never compared with each other below.

## 2. Gate G1: does training on the projects help enough?

**Three measurements.** Only the last one counts; the first two are superseded.

| measurement | items | B6's eight attempts | frozen arm | pooled | stage average | verdict |
|---|---|---|---|---|---|---|
| C3 | 160 whole proofs | one answer seed for all (fault) | B1, retrieved | +7.5 (+2.5 to +12.5) | +6.2 (−0.6 to +12.3) | not passed; superseded |
| N2 | 763 (475 whole, 288 finer) | one answer seed for all (fault) | B0, curated | +6.2 (+4.0 to +8.5) | +7.0 (+4.4 to +9.9) | failed; superseded |
| N2fix | the same 763 | one seed per attempt | B0, curated | +13.2 (+10.6 to +16.1) | +15.5 (+12.3 to +19.5) | passes |

[runs/C3/g1/c2_report.json, runs/N2/report.json, runs/N2fix/report.json; differences in points of pass@8, 95% intervals]

**Why they differ.** C3 to N2: N2 used more items (finer steps added), checked axioms, and compared with B0 by its own arm rule, while C3 compared with the better frozen arm (B1). N2 to N2fix: only the answer seed. In the mode used for G1 the model reasons first and writes its answer in a second request, and C3 and N2 gave every second request the same seed. B6 had learned to skip the reasoning, so its eight second requests on an item had the same prompt and the same seed and mostly gave the same answer: its pass@8 was close to a pass@1. N2fix regenerated B6 with N2's adapter, prompts, configuration and checker, changing only the seed (N_PLAN 2c, committed before the first new sample). B0 and B1 reason normally and kept their N2 samples.

| arm, 763 gate items | items with one distinct candidate | pass@1 | pass@8 |
|---|---|---|---|
| B0, frozen | 132 | 0.7% | 3.9% |
| B6, N2 (shared seed) | 642 | 10.0% | 10.1% |
| B6, N2fix (seed per attempt) | 191 | 10.3% | 17.2% |

[runs/N2fix/extras.json; unweighted item means, no intervals]

"One distinct candidate" overstates repetition. An attempt without an extractable candidate counts as the same empty answer, and over all 884 generated items 165 of the 205 such items of B6 (N2fix, curated) have no extractable candidate in any attempt, so about 40 items are genuinely repeated proofs. [findings_n2fix.json] That B6's attempts shared their reasoning is inferred from reasoning signatures (length, token count), because N2 stored raw text for only 56 of 7,072 attempts per unit. [runs/N2fix/pod/cause_counts_v2.json]

**Limits that stand next to the pass.**

- *One training seed.* B6 was trained once. The intervals cover items and samples, not a retraining.
- *pass@1 is flat.* B6's pass@1 went from 10.0% to 10.3%; the gain is in pass@8, from attempts that now differ. At pass@1, B6 minus B0 is 9.6 points (unweighted, no interval), below 10, but the gate is defined on pass@8. [runs/N2fix/extras.json]
- *One model.* Only Qwen3-1.7B was trained. The plan's 8B fallback was never run.
- *iris-lean@w2 is at zero for every arm, and that is an extraction failure, not a solving result.* In both B6 modes all 1,088 attempts on its 136 items give no checkable theorem; for B0 it is 1,050 and for B1 998 of 1,088, and none of the rest passes. The stage adds 0 to both sides of the stage average. [findings_n2fix.json]
- *C3's B6 runs have the same seed fault and are not corrected.* In C3's curated B6 run 134 of 160 items have one distinct answer. C3's G1 figures stay as measured. [runs/N2fix/pod/other_runs_counts.json]
- *Different dates.* N2fix's B6 samples are compared with N2's frozen samples, generated earlier by the same code apart from the seed; the checker canary matches N2's.
- *Low rates.* 17.2% trained and 3.9% frozen, pooled pass@8.

**What the pass does not show.** G1 shows that training on these four repositories' proofs helps on their held-out obligations. It does not show that the model learned each project. The pilot (section 4) separates general from project-specific learning on two other repositories, in pass@4 on their gate items:

| repository | frozen base | after training on the other repository alone | after training on both |
|---|---|---|---|
| lean4lean | 0.0 | 11.1 (after FLT) | 12.4 (after FLT plus lean4lean) |
| FLT | 2.3 | 8.2 (after lean4lean) | 9.5 (after lean4lean plus FLT) |

[runs/N4B/report.json]

On lean4lean, 11.1 of the 12.4 points came before any lean4lean training. Part of it is the answer format: in the frozen base 19% of lean4lean samples and 15% of FLT samples had no checkable theorem, and after any training none. [runs/N4B/report.json]

*Inference, not measured:* B6 was trained on all of G1's repositories at once, so a large part of its +13.2 may likewise be general skill (format, Lean habits) rather than knowledge of each project. G1's own data fit this without testing it: outside iris-lean@w2, 21.2% of B0's attempts and 4.0% of B6's (N2fix, curated) have no extractable candidate. [findings_n2fix.json] The pilot did not measure G1's repositories, and no arm trained on other repositories was scored on G1's items, so how much of G1's gain belongs to each project is unknown.

## 3. Gate G2: does sequential training forget?

Forgetting F is the drop from the best earlier model on a stage to the final model on it, averaged over the seven stages before the last.

**C3.** For B2, F was 1.9 points of pass@4 (−0.4 to +7.5): below 5, but 5 was not excluded. The capacity-capped arm B2c (a rank-64 adapter on the top third of the layers) had F 3.5 (+1.6 to +7.1): its interval excludes no forgetting and includes 5. The gate is defined on B2, and N3 did not run B2c again. [runs/C3/run/c3_report.json]

**N3.** With all 763 items, eight samples in every cell and two training seeds, B2 (curated context) had F +0.1 (−1.6 to +1.5). The seeds gave +0.9 (−1.4 to +3.0) and −0.7 (−2.8 to +1.1). N3 generated without a reasoning step, in one request, so the seed fault does not touch it. [runs/N3/report.json]

**What G2 says.** On this stream, with this model, arm and recipe, average forgetting of 5 points or more is excluded. Whether sequential training forgets in general was only weakly tested, for four reasons.

*Little was learned that could be lost.* Same measure as F: pass@4 from eight samples, mean of stages 1 to 7, mean of two seeds.

| model | solve rate | gain over the frozen base |
|---|---|---|
| frozen base | 3.4% | |
| just before training on the stage | 7.6% | |
| right after training on the stage | 13.7% | +10.3 (+7.9 to +13.0) |
| after the last stage | 15.8% | +12.3 (+9.8 to +15.1) |

[findings_learned.json]

Training on a stage itself added +6.1 points (+3.7 to +8.3) over the model just before it. An average loss of 5 points would mean losing 82% of that, or 36% of everything the model could solve right after training. The gain is also uneven:

| stage | just before | right after | at the end |
|---|---|---|---|
| 1 capless-lean, window 1 | 7.8 | 19.6 | 25.2 |
| 2 lean-formal-reasoning-program, window 1 | 5.3 | 1.4 | 2.2 |
| 3 iris-lean, window 1 | 2.6 | 28.7 | 30.9 |
| 4 clean, window 1 | 2.7 | 2.7 | 4.6 |
| 5 capless-lean, window 2 | 25.9 | 37.7 | 43.0 |
| 6 lean-formal-reasoning-program, window 2 | 9.2 | 6.1 | 4.6 |
| 7 iris-lean, window 2 | 0.0 | 0.0 | 0.0 |

[findings_learned.json] Only stages 1, 3 and 5 rose clearly when trained. Single-stage values have no intervals.

*Stage 7 is a structural zero.* No model solved any gate item of iris-lean's second window, so its forgetting is 0 by construction. Over the other six stages the estimate would be 7/6 as large, still about 0.1. [runs/N3/report.json]

*The stream rehearses itself.* Four repositories appear twice each. Scores on earlier stages rose by 2.0 points (0.6 to 3.5) between their own training and the end, which fits rehearsal, though N3 cannot separate that from general improvement. [findings_learned.json]

*The stages are small and few.* Training sets run from 135 to 740 items per stage, and only seven stages can be scored. [runs/N2/sets.json]

**Measurement notes.** The plan's formula takes the best of several noisy scores and subtracts the last, which reports forgetting where there is none: +1.9 to +2.4 points in simulation. N3 picks the best model on half of the proofs and reads the drop on the other half, then swaps; in simulation that is off by less than 0.1 points. The change was committed before N3's training [docs/N_PLAN.md 4a; runs/N3/report.json; N3.md]. In C3, 52 candidate proofs crashed the checker and seven file prefixes were stopped by a memory guard, leaving 205 candidates unchecked; counting every one as a success raises B2's F only from 1.9 to 2.6 points. In N3 every candidate was checked. [C3.md, runs/C3/run/crash_sensitivity.json]

## 4. The pilot: how much does a new stage teach?

N4A looked for a longer, more varied stream outside VeriSoftBench's 23 repositories and found 15 viable repositories in 10 different areas, each built and extracted on the pod. It also worked out that 5 points of forgetting can show only if each stage teaches about 10 points of pass@4 that the model did not have just before. [N4A.md]

N4B measured that gain on two of them, lean4lean and FLT, with Qwen3-1.7B, B2 and N3's recipe, in both orders, one training seed per order. The second stage's gain over the model just before it:

| repository | gain, pass@4 points |
|---|---|
| FLT (after lean4lean, then FLT) | +1.3 (−1.3 to +3.9) |
| lean4lean (after FLT, then lean4lean) | +1.3 (−0.3 to +3.6) |
| mean | +1.3 (−0.2 to +3.0) |

[runs/N4B/report.json]

The reading fixed beforehand (N_PLAN 7a) is "too little". At that gain, a full stream of 10 stages with two seeds would detect total forgetting with power 0.79 and the loss of half the gain with power 0.25. [runs/N4B/report.json] Limits: one seed per order, whole proofs only, 69 and 78 gate items, and 8 samples in one cell left unchecked, which cannot change the main figure. [N4B.md]

## 5. What this does and doesn't say about dreaming

Dreaming was never tested on Lean. No dream was generated, filtered or trained on in C2 to N4B, so nothing here counts for or against it, and none of the plan's claims C1 to C5 has been tested. The toy results (S2, S3) are about a toy world and a frozen 0.8M-parameter base, not about Lean.

## 6. What is open

Listed for Ben and andy to decide; no recommendation is made here.

- **The 8B pilot.** N4B again with Qwen3-8B, to see whether a larger model learns more per stage. N4B's sketch: about 7 A100-hours, about $15 at Runpod prices fetched 2026-12-26. Needs a spend decision; not run. [N4B.md]
- **The full stream.** N4A's 10 stages with two seeds: 38.9 GPU-hours on the RTX 3090 at the pilot's measured rates. At the pilot's gain its power is as in section 4. [runs/N4B/report.json]
- **C4.** The plan's stage in which the dreaming arms are compared with the baselines on Lean (with C5, gate G3; G0.md moved the dreaming questions there). Not started. [G0.md]
- Within G1: a second B6 training seed, and C3's B6, which is not corrected.

## 7. What was changed from the plan

The thresholds, 10 and 5 points, were never changed.

| changed | from | to | reason |
|---|---|---|---|
| repositories | five, ten stages | four, eight stages | lean-mlir did not build within the plan's 30-minute limit (C0); N2 tried again and stopped when the rest was projected at about 69 CPU-hours against 8 allowed |
| shortlist | iris-lean, loom, veil, clean, capless-lean | loom and veil replaced by lean-mlir and lean-formal-reasoning-program | the shortlist failed the plan's own selection rule |
| obligations | all new theorems | those proved by `sorry` left out | they have no proof to learn or check against |
| bases for G1 | three | Qwen3-1.7B only | it solved most in C2 |
| G1 items | whole obligations | whole plus finer steps (N2) | the plan's second fallback; the first, an 8B base, was not tried |
| trivial items | in the score | reported apart (N2, N3) | simple tactics close them |
| G1 estimator | stage average (C3) | pooled, with the stage average beside it (N2) | narrower interval; both had to reach 10 |
| G1 sampling | one answer seed for all attempts | one seed per attempt (N2fix, N_PLAN 2c) | the shared seed made B6's attempts mostly one |
| solved rule | Lean accepts, no `sorry` | also standard axioms only (N2, N3) | excludes proofs that lean on extra axioms |
| G2 estimator | best earlier score minus last | cross-fitted over proofs (N3) | the plan's formula is biased upwards |
| G2 runs | one | mean of two training seeds (N3) | to see variation between trainings |
| arms in N3 | B2 and the smaller-adapter B2c | B2 only, curated context | the gate is defined on B2 |
| development repositories | the plan's shortlist | new repositories outside the 23 for N4 (N_PLAN 7) | andy's decision, which Ben can override |

[C0.md, C1prep.md, ISSUES.md, C2.md, C3.md, N2.md, N2fix.md, N4A.md, docs/N_PLAN.md]

## 8. Superseded statements and disagreements between reports

1. **G1's verdict.** C3.md ("G1 not passed") and N2.md ("G1 fails") are superseded by N2fix: both measured B6 with the shared seed. The earlier version of this file called G1 "open"; that is superseded too. N2.md and ISSUES.md point to N2fix.
2. **What B6 is.** N2.md calls it "dream-trained". It was fine-tuned on human proofs and pieces of them.
3. **Agreement between samples.** N_PLAN 4a and N3.md treat B6's identical samples (83% of items) as model behaviour. They came from the seed fault. The estimator chosen there had no bias in either scenario, so N3's result stands.
4. **N2fix.md's wording** was corrected in this revision without changing any figure: what "one distinct answer" counts, iris-lean@w2, the 64-token condition of the 12.2%, shared reasoning as an inference from signatures, the two counts 720/700 and 736/713, and where the run's configuration is kept.
5. **Precision of N3.** N2.md expected a half-width of about 2.8 points; N3 observed about 1.6. N2's forecast used another estimator.
6. **The frozen model's rate.** Stage-average pass@8 is 4.2% in N2 and 5.0% in N3. N2 lets it reason first and N3 does not, so the levels should not be compared.
7. **What counts as solved.** C3 did not check axioms; N2, N2fix and N3 did. C3's levels may be slightly generous.
8. **Size of the training set.** N3's order said about twice C3's; it is 1.5 times (3,171 against 2,053). N3.md already corrects this.

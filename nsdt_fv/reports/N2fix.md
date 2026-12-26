# N2fix: G1 re-measured with per-attempt answer seeds (task t-2026-12-26-nsdt-fv-g1-seed-fix)

## Summary

The task was to correct N2's G1 measurement. In reasoning mode, c3_gen.py writes each answer in a second request, and N2 gave every second request the same seed. B6 produced empty reasoning on every attempt, so all 8 attempts on an item were in effect the same sample (about 90% of same-item answer pairs in which both answers have at least 64 tokens were identical, N_PLAN 2c.1, and 720/700 of 884 items had only one distinct answer text; counted by extracted candidate, as in the tables below, it is 736/713, see "Two counts of one distinct answer"). That the reasoning was empty everywhere is inferred from reasoning signatures (length and token count): N2 stored raw text for only 56 of the 7,072 attempts per unit, and all 56 of B6's are the empty think block. Its pass@8 was really closer to a pass@1. The fix gives each attempt its own seed (N_PLAN 2c, committed before any regeneration). B6 curated and B6 retrieved were regenerated with N2's adapter, prompts, configuration and checker. B0 and B1 reason normally: under 1% of their attempts share a reasoning signature with another attempt on their item, so 2c.4 keeps their N2 outcomes.

**G1 now passes.** With N2's unchanged script (nsdt_fv/n2/n2_report.py), B6 curated minus B0 is **+13.2 points pooled, 95% CI [+10.6, +16.1]**, and the stage average is **+15.5 [+12.3, +19.5]**. Both intervals lie above +10. N2 reported +6.2 and +7.0 (fail). Finer obligations now gain too: +9.4 [+5.6, +13.8] pooled, where N2 had +1.4 [-1.4, +4.5]. Still open: B6 has one training seed, so the intervals don't cover training variation. iris-lean@w2 is at zero for every arm, and that is an extraction failure, not a solving result: no B6 attempt there yields a checkable candidate (1,088 of 1,088 per mode), nor do 1,050 (B0) and 998 (B1) of the 1,088 frozen attempts, and the few extracted candidates all fail. The same seed defect also affects the earlier C3 B6 runs (100% of attempts share a reasoning signature, 134/137 of 160 items with one distinct answer); those runs are not corrected here.

## Self-check

| row | status | evidence |
|---|---|---|
| A1 cause confirmed or refuted with counts from the stored texts | done | Confirmed. runs/N2fix/pod/cause_counts_v2.json, from N2's stored generations: B6 curated: all 7,072 attempts share a reasoning signature (inferred from signatures: raw text is stored for 56 of 7,072 attempts, all 56 the empty think block); 22,579 of 24,752 same-item same-signature pairs (all pairs, no length condition) have identical answers; 720 of 884 items have one distinct answer text (736 by extracted candidate, see "Two counts of one distinct answer"). B6 retrieved: 22,195 / 24,752, 700 items. B0 0.42% share a reasoning signature (15 pairs, 0 identical answers), B1 0.54% (19 pairs, 0). Adapter stored and matching: sha256 0beabcac... for ~/n2/g1/adapters/qwen3-1.7b/adapter_model.safetensors and its epoch_2 copy (sha256sum on the pod, 2026-12-26), mtime 22:40:02Z = N2 training end, as recorded in N_PLAN 2c.3 |
| A2 amendment before the first new generation; everything else N2's | done | git log: e6847c2 N_PLAN 2c at 01:53:16 -0700 (08:53:16Z); first generation (pilot) started 08:58:14Z (runs/N2fix/pod/logs/queue.driver.log). Threshold 0.10, the 763 items (sets.json byte-identical), estimators, strict solved rule, bootstrap (seed 20261223) are N2's n2_report.py, run unchanged; adapter sha as above |
| A3 G1 again with every breakdown beside N2 | done | Pooled +13.2 [10.6, 16.1], stage average +15.5 [12.3, 19.5]: pass (N2 +6.2 / +7.0, fail). Whole only +15.6, finer only +9.4 (N2 +9.1 / +1.4), each stage, pass@1, pass@8 and distinct answers per item, all beside N2's figures: sections Results and pass@1/pass@8 below (runs/N2fix/report.json, runs/N2fix/extras.json) |
| A4 say plainly if B6's attempts are still mostly identical | done | They are not: mean distinct answers per item 1.19 -> 5.46 (curated), 1.24 -> 5.51 (retrieved); one-distinct items 736 -> 205 and 713 -> 209. Of the 205 and 209, 165 and 166 have no extractable candidate in any attempt (136 of each on iris-lean@w2), so about 40 (curated) and 43 (retrieved) items are genuinely repeated proofs (reports/findings_n2fix.json). Among same-item pairs in which both answers have at least 64 tokens, 12.2% are still identical (2,407 of 19,768 curated, 2,416 of 19,740 retrieved; pod/gens/*/repeat_guard.json), all after identical (empty) reasoning. So N2's G1 result does not stand; the corrected one replaces it |
| A5 N2 unchanged, pointers, other runs listed | done | git diff main -- nsdt_fv/runs/N2 empty; pointer in reports/N2.md line 84 and reports/ISSUES.md item 79. Other runs (pod/other_runs_counts*.json): C3 B6 affected (134 / 137 of 160 items one distinct answer), not corrected here; C3 B0/B1 and C2s at most 0.62%, not affected; C2 kimina has no reasoning budget mode, not affected; N3 runs without thinking, not affected |
| A6 recompute from committed outcomes; SHA256SUMS; GPU time | done | python3 nsdt_fv/g1fix/g1fix_report.py report and g1fix_extras.py read only committed runs/N2, runs/N2fix files; canary on N2's outcomes reproduces runs/N2/report.json exactly. sha256sum -c runs/N2fix/SHA256SUMS: OK. GPU time (queue.driver.log): pilot 4.8 min, B6 curated 56.6 min, B6 retrieved 67.8 min, total 2.15 GPU-hours on the RTX 3090 (cap 12). Checks ran on CPU |
| U1 new run differs from N2 only in the seeds | done | git diff efef6bd 2afe63b -- c3_gen.py: only the second-request SamplingParams seed changes; answer_seed and reasoning_sha are recorded fields, and the guard only reads them (it never fired). Same adapter sha, N2's gcfg (seed 0, T 0.6, top-p 0.95, think 2048, cap, n 8), prompts, generation order, checker (canary 884/884 as N2) and report script |
| U2 not only the helpful number | done | All four arms, all four contrasts, whole/finer/trivial strata, every stage, pass@1 and pass@8 are reported beside N2's, including what doesn't help: pass@1 is about unchanged, clean@w1 pass@1 fell, iris-lean@w2 is 0 for every arm (an extraction failure), 12.2% of pairs with both answers at least 64 tokens remain identical, C3 is still uncorrected, one training seed |

Standing checks:

| check | answer | how I know |
|---|---|---|
| Everything committed (git status clean); pushed | yes; push n/a | git status -s empty after the result commit; the order says commit, never push |
| Checksums pass | yes | sha256sum -c runs/N2fix/SHA256SUMS OK; pod generations pinned in runs/N2fix/pod_outputs.sha256 (60 files) |
| Credit for code or data used | yes | N2's n2_report.py, c3_gen.py, checker and outcomes are the project's own, named in Provenance; Qwen3-1.7B and vLLM as in N2 |
| No note or chat text in a repository | yes | grep of all lines added since efef6bd for chat/bot/note markers: 0 hits |
| Full test suite run | yes | python3 -m pytest -q from the repo root: 152 passed, 0 failed, rc=0 |
| Numbers from the final runs only | yes | from runs/N2fix/report.json, runs/N2fix/extras.json (final B6 units) or N2's runs/N2; no pilot numbers |

## Results (N2's strict solved rule, pass@8)

| arm | combined | whole | finer |
|---|---|---|---|
| B0 curated (N2) | 3.9 [2.5, 5.7] | 3.4 [1.9, 5.1] | 4.9 [2.1, 8.6] |
| B1 retrieved (N2) | 2.4 [1.4, 3.4] | 1.5 [0.4, 2.5] | 3.8 [1.9, 5.9] |
| B6 curated, new (N2: 10.1) | 17.2 [14.4, 20.2] | 19.0 [15.8, 22.1] | 14.2 [9.7, 19.6] |
| B6 retrieved, new (N2: 8.7) | 15.1 [12.5, 17.9] | 17.9 [15.0, 21.1] | 10.4 [6.6, 15.0] |

| contrast (points) | pooled, new | stage average, new | N2 pooled / stage |
|---|---|---|---|
| **G1: B6c - B0** | **+13.2 [10.6, 16.1]** | **+15.5 [12.3, 19.5]** | +6.2 / +7.0 |
| B6c - B1 | +14.8 [12.2, 17.7] | +17.6 [14.5, 21.5] | +7.7 / +9.0 |
| B6r - B0 | +11.1 [8.5, 14.0] | +13.0 [9.8, 16.8] | +4.7 / +5.3 |
| B6r - B1 | +12.7 [10.2, 15.6] | +15.1 [12.2, 18.7] | +6.3 / +7.4 |
| whole only | +15.6 [12.4, 19.0] | +18.6 [13.8, 23.7] | +9.1 / +10.1 |
| finer only | +9.4 [5.6, 13.8] | +12.3 [7.2, 18.4] | +1.4 / +1.9 |
| trivial whole (18) | +11.1 [0, 27.8] | +9.8 [0, 23.2] | +5.6 / +6.3 |
| trivial finer (103) | +15.5 [7.2, 25.0] | +11.0 [-2.2, 21.5] | +1.0 / -5.5 |

Per stage (G1, pooled): capless-lean w1 +25.3, w2 +41.5; iris-lean w1 +26.7, w2 0 (an extraction failure in every arm, see Limits); clean w1 +4.3, w2 +6.2; lean-formal-reasoning-program w1 +8.8, w2 +11.1.

A5 with the new B6 rows: ICC frozen 0.286 (unchanged), B6 0.417 (N2: 0.365), difference 0.347 (N2: 0.227).

## pass@1, pass@8 and distinct answers per item (N2 / new)

From runs/N2fix/extras.json (nsdt_fv/g1fix/g1fix_extras.py; strict solved rule, unweighted item means, no bootstrap). B0 and B1 are N2's rows in both columns (2c.4). 'all' = the 884 generated items, 'combined' = the 763-item G1 set. Distinct answers count distinct extracted candidates: an attempt without an extractable candidate counts as one shared empty value, so 'one distinct answer' includes items where nothing was extracted in any attempt. After the fix that is 165 of B6 curated's 205 such items and 166 of B6 retrieved's 209 (136 each on iris-lean@w2), and all of B0's 137 and B1's 111 (reports/findings_n2fix.json).

| arm | items | n | pass@1 % | pass@8 % | distinct answers (mean of 8) | items with one distinct answer |
|---|---|---|---|---|---|---|
| B0 | all | 884 | 1.6 / 1.6 | 5.9 / 5.9 | 5.83 / 5.83 | 137 / 137 |
| B0 | combined | 763 | 0.7 / 0.7 | 3.9 / 3.9 | 5.76 / 5.76 | 132 / 132 |
| B0 | stage:capless-lean@w1 | 99 | 2.5 / 2.5 | 10.1 / 10.1 | 7.11 / 7.11 | 0 / 0 |
| B0 | stage:lean-formal-reasoning-program@w1 | 34 | 0.4 / 0.4 | 2.9 / 2.9 | 6.35 / 6.35 | 0 / 0 |
| B0 | stage:iris-lean@w1 | 105 | 1.2 / 1.2 | 9.5 / 9.5 | 7.32 / 7.32 | 0 / 0 |
| B0 | stage:clean@w1 | 184 | 0.1 / 0.1 | 1.1 / 1.1 | 6.16 / 6.16 | 14 / 14 |
| B0 | stage:capless-lean@w2 | 65 | 1.7 / 1.7 | 9.2 / 9.2 | 7.29 / 7.29 | 1 / 1 |
| B0 | stage:lean-formal-reasoning-program@w2 | 27 | 0.0 / 0.0 | 0.0 / 0.0 | 7.33 / 7.33 | 0 / 0 |
| B0 | stage:iris-lean@w2 | 136 | 0.0 / 0.0 | 0.0 / 0.0 | 1.28 / 1.28 | 109 / 109 |
| B0 | stage:clean@w2 | 113 | 0.2 / 0.2 | 0.9 / 0.9 | 6.42 / 6.42 | 8 / 8 |
| B1 | all | 884 | 1.3 / 1.3 | 4.2 / 4.2 | 5.72 / 5.72 | 111 / 111 |
| B1 | combined | 763 | 0.4 / 0.4 | 2.4 / 2.4 | 5.67 / 5.67 | 108 / 108 |
| B1 | stage:capless-lean@w1 | 99 | 0.6 / 0.6 | 3.0 / 3.0 | 6.98 / 6.98 | 0 / 0 |
| B1 | stage:lean-formal-reasoning-program@w1 | 34 | 0.0 / 0.0 | 0.0 / 0.0 | 5.74 / 5.74 | 0 / 0 |
| B1 | stage:iris-lean@w1 | 105 | 0.7 / 0.7 | 4.8 / 4.8 | 7.37 / 7.37 | 0 / 0 |
| B1 | stage:clean@w1 | 184 | 0.5 / 0.5 | 3.3 / 3.3 | 5.86 / 5.86 | 11 / 11 |
| B1 | stage:capless-lean@w2 | 65 | 1.5 / 1.5 | 6.2 / 6.2 | 7.20 / 7.20 | 0 / 0 |
| B1 | stage:lean-formal-reasoning-program@w2 | 27 | 0.0 / 0.0 | 0.0 / 0.0 | 6.78 / 6.78 | 0 / 0 |
| B1 | stage:iris-lean@w2 | 136 | 0.0 / 0.0 | 0.0 / 0.0 | 1.66 / 1.66 | 89 / 89 |
| B1 | stage:clean@w2 | 113 | 0.0 / 0.0 | 0.0 / 0.0 | 6.30 / 6.30 | 8 / 8 |
| B6c | all | 884 | 11.3 / 11.5 | 11.4 / 19.3 | 1.19 / 5.46 | 736 / 205 |
| B6c | combined | 763 | 10.0 / 10.3 | 10.1 / 17.2 | 1.18 / 5.35 | 642 / 191 |
| B6c | stage:capless-lean@w1 | 99 | 20.2 / 22.1 | 20.2 / 35.4 | 1.12 / 5.61 | 88 / 6 |
| B6c | stage:lean-formal-reasoning-program@w1 | 34 | 2.9 / 2.9 | 2.9 / 11.8 | 1.24 / 6.74 | 28 / 2 |
| B6c | stage:iris-lean@w1 | 105 | 25.7 / 25.2 | 25.7 / 36.2 | 1.12 / 5.35 | 94 / 16 |
| B6c | stage:clean@w1 | 184 | 2.7 / 1.5 | 2.7 / 5.4 | 1.36 / 6.86 | 125 / 16 |
| B6c | stage:capless-lean@w2 | 65 | 32.1 / 35.0 | 32.3 / 50.8 | 1.09 / 5.14 | 59 / 5 |
| B6c | stage:lean-formal-reasoning-program@w2 | 27 | 3.7 / 6.0 | 3.7 / 11.1 | 1.04 / 7.33 | 26 / 0 |
| B6c | stage:iris-lean@w2 | 136 | 0.0 / 0.0 | 0.0 / 0.0 | 1.00 / 1.00 | 136 / 136 |
| B6c | stage:clean@w2 | 113 | 1.0 / 2.0 | 1.8 / 7.1 | 1.30 / 7.12 | 86 / 10 |
| B6r | all | 884 | 10.0 / 10.2 | 10.1 / 17.6 | 1.24 / 5.51 | 713 / 209 |
| B6r | combined | 763 | 8.6 / 8.9 | 8.6 / 15.1 | 1.23 / 5.37 | 620 / 199 |
| B6r | stage:capless-lean@w1 | 99 | 18.2 / 16.7 | 18.2 / 27.3 | 1.16 / 5.71 | 84 / 10 |
| B6r | stage:lean-formal-reasoning-program@w1 | 34 | 0.0 / 1.5 | 0.0 / 8.8 | 1.32 / 6.29 | 25 / 2 |
| B6r | stage:iris-lean@w1 | 105 | 21.9 / 23.0 | 21.9 / 37.1 | 1.13 / 5.49 | 91 / 16 |
| B6r | stage:clean@w1 | 184 | 1.6 / 2.3 | 1.6 / 4.9 | 1.42 / 6.88 | 124 / 18 |
| B6r | stage:capless-lean@w2 | 65 | 28.5 / 31.1 | 29.2 / 43.1 | 1.19 / 5.15 | 56 / 8 |
| B6r | stage:lean-formal-reasoning-program@w2 | 27 | 3.7 / 3.7 | 3.7 / 11.1 | 1.22 / 7.07 | 22 / 0 |
| B6r | stage:iris-lean@w2 | 136 | 0.0 / 0.0 | 0.0 / 0.0 | 1.00 / 1.00 | 136 / 136 |
| B6r | stage:clean@w2 | 113 | 1.8 / 1.1 | 1.8 / 5.3 | 1.36 / 7.21 | 82 / 9 |

pass@1 barely moves for B6 (curated 11.3 -> 11.5 on all items; clean@w1 drops 2.7 -> 1.5): the gain is in pass@8, from attempts that now differ. That is what the fix should change and nothing else.

## Who else has the defect (counts only, pod/other_runs_counts*.json)

- C3 B6 (qwen3-1.7b, both modes): 100% of attempts share a reasoning signature; 2,781 / 2,823 identical same-reasoning pairs; 134 / 137 of 160 items have one distinct answer. Affected, not corrected here.
- C3 B0/B1, C2s (all models): at most 0.62% share reasoning and no item has one distinct answer. Not affected in practice.
- C2 kimina-prover B0/B1: 90-93% share the reasoning signature, but 0 identical answers. These are non-reasoning outputs, so the signature is trivially shared. Not affected.

## Decisions taken inside the order

- I kept B0/B1 by the 2% rule fixed in 2c.4 before generation. I didn't regenerate them.
- B6 still produces empty reasoning with the fixed seed, so 12% of same-item pairs with both answers at least 64 tokens remain identical. 2c.2 counts these as the model's own agreement, so they didn't stop the run.

## Limits

- One B6 training seed. The CIs cover sampling and items, not training.
- iris-lean@w2 (136 parents) is at zero for every arm, and that is an extraction failure, not a solving result: all 1,088 B6 attempts per mode end with no theorem in the Lean block, and 1,050 (B0) and 998 (B1) of 1,088 frozen attempts have no extractable candidate; the 38 and 90 extracted ones all fail (reports/findings_n2fix.json). It adds 0 to both sides of the stage average.
- Shared reasoning is inferred from signatures (length, token count), not read from text: N2 stored raw text for 56 of 7,072 attempts per unit (pod/cause_counts_v2.json, stored_raw).
- G1 compares regenerated B6 samples against N2's frozen-arm samples from a different date. Same code path except the seed, same checker; the checker canary matches N2's.

## Two counts of one distinct answer (720/700 and 736/713)

The two pairs count different things. 720 (curated) and 700 (retrieved) come from pod/cause_counts_v2.json (distinct_answers_hist), counted on the pod over N2's generated answers. 736 and 713 come from extras.json, which counts distinct extracted candidate hashes ('cand') in the committed outcomes; there every attempt without an extractable candidate has the same value (null), and answers that differ only outside the extracted proof give the same candidate. The second count therefore merges answers that the first keeps apart. B0 shows the difference plainly: by answer, 878 of its 884 items have 8 distinct answers and none has one; by candidate, 338 have 8 and 137 have one, all 137 without any extractable candidate (reports/findings_n2fix.json). The script that wrote cause_counts_v2.json is not committed, so its exact answer key (full text or a signature) is read from its field names and from this comparison, not from code.

## Configuration of the run

The per-unit generation configs (~/g1fix/cfg/<unit>.json on the pod, written by gcfg in nsdt_fv/g1fix/g1fix_queue.sh) are not committed. They are not on pop-os and are not among the files listed in runs/N2fix/pod_outputs.sha256, and the pod was not accessed for this revision, so they could not be committed here. Their content follows from gcfg in the committed script (model, N2's adapter, LoRA rank 32, n 8, temperature 0.6, top-p 0.95, think budget 2,048, max prompt tokens 4,096, chunk 32, seed 0, raw_every 16), except answer_budget, which gcfg reads on the pod from ~/c3/cap.json (6,144 by N_PLAN 2c.3).

## Wording revision (t-2026-12-26-nsdt-fv-writeup-2)

No figure was changed. Corrected: what 'one distinct answer' counts and how many such items are genuine repeats (Summary, A4, the pass@1 table note); iris-lean@w2 described as an extraction failure, not unsolved (Summary, U2, Results, Limits); the 64-token condition of 12.2% and of the ~90% (Summary, A4, U2, Decisions); shared reasoning stated as inferred from signatures (Summary, A1, Limits, other runs); the two counts 720/700 and 736/713 explained (section above); the run's configuration (section above). New counts come from reports/findings_n2fix.py, which reads only committed outcomes.

## Provenance

Branch hive/t-2026-12-26-nsdt-fv-g1-seed-fix on main efef6bd. Commits: 2afe63b (fix, guard, tests), e6847c2 (N_PLAN 2c), c44740f (pod queue), 16d992a (checkloop), ed346fe (g1fix_report.py), and the result commit (this report, runs/N2fix). Recompute: `python3 nsdt_fv/g1fix/g1fix_report.py` (runs n2_report.py unchanged on runs/N2fix). runs/N2fix/SHA256SUMS lists all 18 files. Pod-side generations: sha256 in runs/N2fix/pod_outputs.sha256 (60 files). Pod-side generations stay on the pod (~/g1fix); their guard summaries and check summaries are committed under runs/N2fix/pod.

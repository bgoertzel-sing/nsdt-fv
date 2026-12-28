# Figures of FINDINGS_DRAFT.md and their sources

Written by findings_check.py. "yes" means the text, formatted from the source, stands in the draft.

| figure | text in the draft | source | matches |
|---|---|---|---|
| C3 G1, pooled and stage average | +7.5 (+2.5 to +12.5) / +6.2 (−0.6 to +12.3) / not passed | runs/C3/g1/c2_report.json | yes |
| C3 G1, frozen arm | B1, retrieved | runs/C3/g1/c2_report.json | yes |
| N2 G1, pooled and stage average | +6.2 (+4.0 to +8.5) / +7.0 (+4.4 to +9.9) / failed | runs/N2/report.json | yes |
| frozen arm by the same rule: B1 in C3, B0 in N2 | only the winner differs, B1 in C3 and B0 in N2 | runs/N2/report.json | yes |
| N2 items | 763 items (475 whole proofs, 288 finer steps) | runs/N2/report.json | yes |
| N2 items, whole and finer | 475 whole proofs, 288 finer steps | runs/N2/report.json | yes |
| N2fix G1, first paragraph | +13.2 points of pass@8 pooled (+10.6 to +16.1) and +15.5 as a stage average (+12.3 to +19.5) | runs/N2fix/report.json | yes |
| N2fix G1, table | +13.2 (+10.6 to +16.1) / +15.5 (+12.3 to +19.5) / passes | runs/N2fix/report.json | yes |
| N2fix G1 threshold | threshold of 10 | runs/N2fix/report.json | yes |
| N2fix rates | 17.2% trained and 3.9% frozen, pooled pass@8 | runs/N2fix/report.json | yes |
| extras B0, frozen | B0, frozen / 132 / 0.7% / 3.9% | runs/N2fix/extras.json | yes |
| extras B6, N2 (shared seed) | B6, N2 (shared seed) / 642 / 10.0% / 10.1% | runs/N2fix/extras.json | yes |
| extras B6, N2fix (seed per attempt) | B6, N2fix (seed per attempt) / 191 / 10.3% / 17.2% | runs/N2fix/extras.json | yes |
| pass@1 flat | pass@1 went from 10.0% to 10.3% | runs/N2fix/extras.json | yes |
| pass@1 difference | At pass@1, B6 minus B0 is 9.6 points | runs/N2fix/extras.json | yes |
| one distinct without candidate | 884 generated items 165 of the 205 | reports/findings_n2fix.json | yes |
| genuinely repeated | about 40 items are genuinely repeated proofs | reports/findings_n2fix.json | yes |
| iris-lean@w2, B6 | all 1,088 attempts on its 136 items have no extractable candidate | reports/findings_n2fix.json | yes |
| iris-lean@w2, B0 and B1 | for B0 it is 1,050 and for B1 998 of 1,088 | reports/findings_n2fix.json | yes |
| no candidate outside iris-lean@w2 | 21.2% of B0's attempts and 4.0% of B6's | reports/findings_n2fix.json | yes |
| stored raw text | 56 of 7,072 attempts per unit | runs/N2fix/pod/cause_counts_v2.json | yes |
| C3 B6 seed fault | 134 of 160 items have one distinct answer | runs/N2fix/pod/other_runs_counts.json | yes |
| compare.json sides equal N4B and N4C reports | its 1.7B side equal to runs/N4B/report.json | runs/N4C/compare.json | yes |
| pilots main, FLT (after lean4lean, then FLT) | FLT (after lean4lean, then FLT) / +1.3 (−1.3 to +3.9) / +0.3 (−3.0 to +3.9) / −1.0 (−4.2 to +2.6) | runs/N4C/compare.json | yes |
| pilots main, lean4lean (after FLT, then lean4lean) | lean4lean (after FLT, then lean4lean) / +1.3 (−0.3 to +3.6) / +1.2 (−1.3 to +4.4) / −0.1 (−4.2 to +3.9) | runs/N4C/compare.json | yes |
| pilots main, mean | mean / +1.3 (−0.2 to +3.0) / +0.8 (−1.3 to +3.1) / −0.6 (−3.2 to +2.1) | runs/N4C/compare.json | yes |
| pilots main, first paragraph | +1.3 points of pass@4 (−0.2 to +3.0) with Qwen3-1.7B (N4B) and +0.8 (−1.3 to +3.1) with Qwen3-8B (N4C) | runs/N4B/report.json, runs/N4C/report.json | yes |
| 8B minus 1.7B, main mean | differs from 1.7B's by −0.6 (−3.2 to +2.1) | runs/N4C/compare.json | yes |
| pilots reading | "too little" for both models | runs/N4B/report.json, runs/N4C/report.json | yes |
| transfer, lean4lean, 1.7B | lean4lean, 1.7B / 0.0 / +11.1 (+4.8 to +18.1) / +12.4 (+5.5 to +20.0) / 0.89 (0.70 to 1.03) | runs/N4C/compare.json | yes |
| transfer, lean4lean, 8B | lean4lean, 8B / 8.1 / +9.2 (+2.7 to +16.4) / +10.4 (+3.6 to +17.7) / 0.88 (0.54 to 1.19) | runs/N4C/compare.json | yes |
| transfer, lean4lean, 8B minus 1.7B | lean4lean, 8B minus 1.7B / +8.1 (+3.0 to +13.9) / −1.9 (−8.5 to +4.6) / −2.0 (−8.5 to +4.5) | runs/N4C/compare.json | yes |
| transfer, FLT, 1.7B | FLT, 1.7B / 2.3 / +6.0 (+1.8 to +11.1) / +7.2 (+2.8 to +12.6) / 0.82 (0.44 to 1.20) | runs/N4C/compare.json | yes |
| transfer, FLT, 8B | FLT, 8B / 6.2 / +1.2 (−1.2 to +4.1) / +1.5 (−1.2 to +4.9) / not defined: the gain after both is not above 0 at 95% | runs/N4C/compare.json | yes |
| transfer, FLT, 8B minus 1.7B | FLT, 8B minus 1.7B / +3.9 (+0.5 to +8.2) / −4.8 (−10.0 to −0.6) / −5.8 (−11.0 to −1.5) | runs/N4C/compare.json | yes |
| shares in section 2 | on lean4lean, 0.89 of 1.7B's and 0.88 of 8B's gain over the frozen base was already there after training on FLT alone, and on FLT 0.82 of 1.7B's (for 8B not defined) | runs/N4C/compare.json | yes |
| 8B starts higher | frozen base +8.1 and +3.9 points, intervals above 0 | runs/N4C/compare.json | yes |
| 8B gained less on FLT | on FLT it gained less over its base, −5.8 (−11.0 to −1.5) | runs/N4C/compare.json | yes |
| pilots, no checkable theorem | in the frozen 1.7B base 19% of lean4lean samples and 15% of FLT samples had no checkable theorem (8B: 16% and 13%) | runs/N4B/report.json, runs/N4C/report.json | yes |
| pilots, after training | after any training none with 1.7B and at most 0.1% with 8B | runs/N4B/report.json, runs/N4C/report.json | yes |
| pilots gate items | (69 and 78 gate items) | runs/N4B/report.json, runs/N4C/report.json | yes |
| N4B power | total forgetting with power 0.79 and the loss of half the gain with power 0.25 | runs/N4B/report.json | yes |
| N4B full stream hours | 10 stages with two seeds: 38.9 GPU-hours | runs/N4B/report.json | yes |
| N4C power | with power 0.36 and 0.08 at 8B's measured gain | runs/N4C/report.json | yes |
| N4C full stream hours and cost | 61.5 GPU-hours on an A100 with 8B, USD 134.69 at USD 2.19 per hour | runs/N4C/compare.json | yes |
| N4C pilot GPU-hours | The 8B pilot used 4.16 GPU-hours | runs/N4C/compare.json | yes |
| N4C unchecked upper bound | 8B's 14 would give −0.7 (−3.4 to +2.1) | runs/N4C/unchecked.json | yes |
| N4C final cost | cost USD 28.28 in all | reports/N4C.md (report text) | yes |
| N4C cost split | about 9.6 to the last GPU use and about 17.7 idle | reports/N4C.md (report text) | yes |
| N4C limit | against a limit of about 25 | reports/N4C.md (report text) | yes |
| N4C idle cause | pop-os's Tailscale key had expired | reports/N4C.md (report text) | yes |
| N4C terminated | The pod was terminated on 2026-12-27 | reports/N4C.md (report text) | yes |
| pilot unchecked samples | 8 samples in one cell left unchecked | reports/N4B.md (report text) | yes |
| C3.md points to N2fix | C3.md point to N2fix.md | reports/C3.md (report text) | yes |
| N4A viable | 15 viable repositories in 10 different areas | reports/N4A.md (report text) | yes |
| N4A needed gain | about 10 points of pass@4 | reports/N4A.md (report text) | yes |
| C3 F | F was 1.9 points of pass@4 (−0.4 to +7.5) | runs/C3/run/c3_report.json | yes |
| C3 B2c F | B2c (a rank-64 adapter on the top third of the layers) had F 3.5 (+1.6 to +7.1) | runs/C3/run/c3_report.json | yes |
| C3 B2c F, first paragraph | lost 3.5 points (+1.6 to +7.1) | runs/C3/run/c3_report.json | yes |
| N3 F | had F +0.1 (−1.6 to +1.5) | runs/N3/report.json | yes |
| N3 F, first paragraph | +0.1 points (−1.6 to +1.5) | runs/N3/report.json | yes |
| N3 F per seed | +0.9 (−1.4 to +3.0) and −0.7 (−2.8 to +1.1) | runs/N3/report.json | yes |
| N3 F over six stages | 7/6 as large, still about 0.1 | runs/N3/report.json | yes |
| stage 7 never solved | No model solved any gate item of iris-lean's second window | runs/N3/report.json | yes |
| plug-in bias | +1.9 to +2.4 points in simulation | runs/N3/report.json | yes |
| cross-fit bias | off by less than 0.1 points | reports/N3.md (report text) | yes |
| B6 sample agreement in N_PLAN 4a / N3 | identical samples (83% of items) | reports/N3.md (report text) | yes |
| C3 crashes as passes | from 1.9 to 2.6 points | runs/C3/run/crash_sensitivity.json | yes |
| C3 crash counts, B2 (10, 2, 81) | 52 candidate proofs | reports/C3.md (report text) | yes |
| C3 crash counts, B2c (42, 5, 124) | leaving 205 candidates unchecked | reports/C3.md (report text) | yes |
| frozen base | frozen base / 3.4% | reports/findings_learned.json | yes |
| just before | just before training on the stage / 7.6% | reports/findings_learned.json | yes |
| right after | right after training on the stage / 13.7% / +10.3 (+7.9 to +13.0) | reports/findings_learned.json | yes |
| at the end | after the last stage / 15.8% / +12.3 (+9.8 to +15.1) | reports/findings_learned.json | yes |
| stage training alone | +6.1 points (+3.7 to +8.3) | reports/findings_learned.json | yes |
| 5 points as shares | 82% of that, or 36% of everything | reports/findings_learned.json | yes |
| rise after own training | rose by 2.0 points (0.6 to 3.5) | reports/findings_learned.json | yes |
| stage 1 | 1 capless-lean, window 1 / 7.8 / 19.6 / 25.2 | reports/findings_learned.json | yes |
| stage 2 | 2 lean-formal-reasoning-program, window 1 / 5.3 / 1.4 / 2.2 | reports/findings_learned.json | yes |
| stage 3 | 3 iris-lean, window 1 / 2.6 / 28.7 / 30.9 | reports/findings_learned.json | yes |
| stage 4 | 4 clean, window 1 / 2.7 / 2.7 / 4.6 | reports/findings_learned.json | yes |
| stage 5 | 5 capless-lean, window 2 / 25.9 / 37.7 / 43.0 | reports/findings_learned.json | yes |
| stage 6 | 6 lean-formal-reasoning-program, window 2 / 9.2 / 6.1 / 4.6 | reports/findings_learned.json | yes |
| stage 7 | 7 iris-lean, window 2 / 0.0 / 0.0 / 0.0 | reports/findings_learned.json | yes |
| frozen stage averages | 4.2% in N2 and 5.0% in N3 | reports/findings_samples.json | yes |
| training items per stage | from 135 to 740 items per stage | runs/N2/sets.json | yes |
| C1 obligations | 2,068 training and 523 test obligations | reports/C1.md (report text) | yes |
| C2 best base | (12 of 160) | reports/C2.md (report text) | yes |
| C3 G2 items | G2 on 363 | reports/C3.md (report text) | yes |
| lean-mlir cost | about 69 CPU-hours against 8 allowed | reports/N2.md (report text) | yes |
| toy base size | frozen 0.8M-parameter base | reports/G0.md (report text) | yes |
| N1 finer items | 288 non-trivial finer test items | reports/N1.md (report text) | yes |

# Figures of FINDINGS_DRAFT.md and their sources

Written by findings_check.py. "yes" means the text, formatted from the source, stands in the draft.

| figure | text in the draft | source | matches |
|---|---|---|---|
| C3 G1, stage average | +6.2 points of pass@8 as a stage average (−0.6 to +12.3) | runs/C3/g1/c2_report.json | yes |
| C3 G1, pooled | +7.5 pooled (+2.5 to +12.5) | runs/C3/g1/c2_report.json | yes |
| N2 G1, pooled | +6.2 pooled (+4.0 to +8.5) | runs/N2/report.json | yes |
| N2 G1, as a stage average | +7.0 as a stage average (+4.4 to +9.9) | runs/N2/report.json | yes |
| N2 G1, first paragraph | +6.2 points pooled (95% interval +4.0 to +8.5) | runs/N2/report.json | yes |
| N2 whole proofs | +9.1 pooled (+6.3 to +11.8) | runs/N2/report.json | yes |
| N2 finer steps | +1.4 (−1.4 to +4.5) | runs/N2/report.json | yes |
| N2 items | 763 items (475 whole proofs, 288 finer steps) | runs/N2/report.json | yes |
| samples B0, frozen | B0, frozen / 137 of 884 / 0.72% / 3.93% | reports/findings_samples.json | yes |
| samples B6, trained | B6, trained / 736 of 884 / 9.96% / 10.09% | reports/findings_samples.json | yes |
| gain from seven more attempts | added 3.2 points for the frozen model and 0.1 for the trained one | reports/findings_samples.json | yes |
| N3 single answers | only 209 and 195 of the same 884 items | reports/findings_samples.json | yes |
| frozen stage averages | 4.2% in N2 and 5.0% in N3 | reports/findings_samples.json | yes |
| C3 distinct answers | 118 distinct answers checked for B6, 662 for B0 | runs/C3/g1/check_summary.*.json | yes |
| C3 F | F was 1.9 points of pass@4 (−0.4 to +7.5) | runs/C3/run/c3_report.json | yes |
| N3 F | F was +0.1 (−1.6 to +1.5) | runs/N3/report.json | yes |
| N3 F, first paragraph | +0.1 points (−1.6 to +1.5) | runs/N3/report.json | yes |
| N3 F per seed | +0.9 (−1.4 to +3.0) and −0.7 (−2.8 to +1.1) | runs/N3/report.json | yes |
| N3 F over six stages | 7/6 as large, still about 0.1 | runs/N3/report.json | yes |
| N3 half-width | N3 observed about 1.6 | runs/N3/report.json | yes |
| stage 7 never solved | No model solved any gate item of iris-lean's second window | runs/N3/report.json | yes |
| plug-in bias | +1.9 to +2.4 points in simulation | runs/N3/report.json | yes |
| cross-fit bias | off by less than 0.1 points | reports/N3.md (report text) | yes |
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
| training items per stage | from 135 to 740 items per stage | runs/N2/sets.json | yes |
| training items, total | (3,171 against 2,053) | runs/N2/sets.json | yes |
| B6 evaluation time | 49 and 56 GPU-minutes | runs/N2/unit_times.json | yes |
| C1 obligations | 2,068 training and 523 test obligations | reports/C1.md (report text) | yes |
| C2 best base | (12 of 160) | reports/C2.md (report text) | yes |
| C3 training items | 2,053 | reports/N3.md (report text) | yes |
| C3 G2 items | G2 on 363 | reports/C3.md (report text) | yes |
| lean-mlir cost | about 69 CPU-hours against 8 allowed | reports/N2.md (report text) | yes |
| N2 forecast half-width | a half-width of about 2.8 points | reports/N2.md (report text) | yes |

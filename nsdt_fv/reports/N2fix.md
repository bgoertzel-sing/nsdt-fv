# N2fix: G1 re-measured with per-attempt answer seeds (task t-2026-12-26-nsdt-fv-g1-seed-fix)

## Summary

The task was to correct N2's G1 measurement. In reasoning mode, c3_gen.py writes each answer in a second request, and N2 gave every second request the same seed. B6 produced empty reasoning on every attempt, so all 8 attempts on an item were in effect the same sample (about 90% of long same-item answer pairs were identical, and 720/700 of 884 items had only one distinct answer). Its pass@8 was really closer to a pass@1. The fix gives each attempt its own seed (N_PLAN 2c, committed before any regeneration). B6 curated and B6 retrieved were regenerated with N2's adapter, prompts, configuration and checker. B0 and B1 reason normally, under 1% of their attempts share reasoning, so 2c.4 keeps their N2 outcomes.

**G1 now passes.** With N2's unchanged script (nsdt_fv/n2/n2_report.py), B6 curated minus B0 is **+13.2 points pooled, 95% CI [+10.6, +16.1]**, and the stage average is **+15.5 [+12.3, +19.5]**. Both intervals lie above +10. N2 reported +6.2 and +7.0 (fail). Finer obligations now gain too: +9.4 [+5.6, +13.8] pooled, where N2 had +1.4 [-1.4, +4.5]. Still open: B6 has one training seed, so the intervals don't cover training variation. iris-lean@w2 is still unsolved by every arm. The same seed defect also affects the earlier C3 B6 runs (100% shared reasoning, 134/137 of 160 items with one distinct answer); those runs are not corrected here.

## Self-check

| row | status | evidence |
|---|---|---|
| Amendment committed before any regeneration | done | e6847c2 (docs/N_PLAN.md 2c) precedes the pod queue start (runs/N2fix/pod/logs/queue.driver.log, 08:58Z) |
| Fix: per-attempt seed, recorded, guarded | done | 2afe63b: c3_lib.answer_seed, answer_seed and reasoning_sha per sample, c3_lib.repeat_guard; tests |
| Pilot before the long run | done | pod/pilot/gens/repeat_guard.json, 16/16 items, rc=0 |
| Both B6 units complete | done | queue.driver.log: 884/884 each, missing=0, rc=0 |
| Guard on the new units | done | 0 shared seeds; identical answers 2,407/19,768 (12.2%, curated) and 2,416/19,740 (12.2%, retrieved), all after identical (empty) reasoning, which 2c.2 counts and does not stop for |
| Checker canary through the production path | done | pod/check_canary.json: 884/884 gt pass; axiom, sorry and 'done' negatives 68/68 never solved (same as N2) |
| Report canary | done | g1fix_report.py run on N2's own outcomes reproduces runs/N2/report.json exactly (runs/N2fix/canary_report_repro.json) |
| B0, B1 kept per 2c.4 | done | shared-reasoning share 0.42% / 0.54% (below 2%) |
| N2's files untouched | done | git diff main -- nsdt_fv/runs/N2 is empty; runs/N2fix/sets.json is byte-identical to runs/N2/sets.json |
| Test suite | done | full suite (python3 -m pytest -q from repo root): 152 passed, 0 failed, rc=0 |
| All code and data used are committed | done | code: 2afe63b, c44740f, 16d992a, ed346fe; inputs are N2's committed runs/N2 files; outputs in runs/N2fix; pod-side generations (60 files) pinned by sha256 in runs/N2fix/pod_outputs.sha256 |
| No notes or chat text in the repository | done | grep of all added lines since efef6bd for chat/bot/note markers: 0 hits |
| Numbers from the final runs only | done | every number in this report comes from runs/N2fix/report.json (final B6 units) or N2's runs/N2/report.json; pilot numbers are not used |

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

Per stage (G1, pooled): capless-lean w1 +25.3, w2 +41.5; iris-lean w1 +26.7, w2 0 (no arm solves anything); clean w1 +4.3, w2 +6.2; lean-formal-reasoning-program w1 +8.8, w2 +11.1.

A5 with the new B6 rows: ICC frozen 0.286 (unchanged), B6 0.417 (N2: 0.365), difference 0.347 (N2: 0.227).

## Who else has the defect (counts only, pod/other_runs_counts*.json)

- C3 B6 (qwen3-1.7b, both modes): 100% of attempts share reasoning; 2,781 / 2,823 identical same-reasoning pairs; 134 / 137 of 160 items have one distinct answer. Affected, not corrected here.
- C3 B0/B1, C2s (all models): at most 0.62% share reasoning and no item has one distinct answer. Not affected in practice.
- C2 kimina-prover B0/B1: 90-93% share the reasoning signature, but 0 identical answers. These are non-reasoning outputs, so the signature is trivially shared. Not affected.

## Decisions taken inside the order

- I kept B0/B1 by the 2% rule fixed in 2c.4 before generation. I didn't regenerate them.
- B6 still produces empty reasoning with the fixed seed, so 12% identical answers remain. 2c.2 counts these as the model's own agreement, so they didn't stop the run.

## Limits

- One B6 training seed. The CIs cover sampling and items, not training.
- iris-lean@w2 (136 parents) is unsolved by every arm. It lowers the stage average equally for all arms.
- G1 compares regenerated B6 samples against N2's frozen-arm samples from a different date. Same code path except the seed, same checker; the checker canary matches N2's.

## Provenance

Branch hive/t-2026-12-26-nsdt-fv-g1-seed-fix on main efef6bd. Commits: 2afe63b (fix, guard, tests), e6847c2 (N_PLAN 2c), c44740f (pod queue), 16d992a (checkloop), ed346fe (g1fix_report.py), and the result commit (this report, runs/N2fix). Recompute: `python3 nsdt_fv/g1fix/g1fix_report.py` (runs n2_report.py unchanged on runs/N2fix). runs/N2fix/SHA256SUMS lists all 17 files. Pod-side generations: sha256 in runs/N2fix/pod_outputs.sha256 (60 files). Pod-side generations stay on the pod (~/g1fix); their guard summaries and check summaries are committed under runs/N2fix/pod.

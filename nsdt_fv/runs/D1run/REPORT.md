# D1run: dream-ahead pilot and step 0 on the pod (t-2026-12-30-nsdt-fv-dream-pilot-run)

Code: START commit 7cadce8 (pilot stage 3 ran on 49d55a3; its prompts, run_pilot.py and common.py are identical in 7cadce8).
Config: nsdt_fv/d1/config.json sha256 f35e4069...f9de9 (= CONFIG.sha256). Model Qwen/Qwen3-1.7B with the N3 P/H adapters
(48/48 sha256 OK). Generator libraries: vllm 0.35.0, torch 2.14.0+cu130, transformers 5.25.1, peft 0.22.0. Seeds: pilot
training seeds 1, 2 and sample_seed 20261230; step 0 training seeds 1, 2 and bootstrap_seed 20261230 (10,000 draws); forensics
sample seeds 20261230+j and 20261230+100+j. Everything below is recomputed from this directory by `nsdt_fv/runs/D1run/recompute.sh`.

## Pod restarts and what was run again

The pod went down three times while this task ran CPU work. At about 15:50Z it vanished (SSH refused the key) and andy
restarted it at about 22:45Z. A second restart came at 23:09:17Z, and at 23:27Z the container sat at its 64 GiB memory limit
again. recover/mem.log shows the cause: one Lean REPL of the step 0 check, on capless-lean@w2, grew to about 60 GB. I stopped
the checker at 23:29:16Z before the pod went down. So the outages were very likely caused by our own check job (n2_check with
8 workers, plus the forensics REPLs at 15:50Z), not by an outside fault.
The restarted pod image also has no /opt/conda python3.12, so ~/c2/venv/bin/python is a dangling link. I installed conda-forge
CPython 3.12.16 (the venv's own version) in ~/d1s0/py312, plus an overlay venv ~/d1s0/venv312 that reads ~/c2/venv's
packages (torch 2.14.0, transformers 5.25.1, the same as the run). ~/c2/venv itself is untouched (scripts/pod/venv312.sh).

Integrity before any rerun (recover/integrity.json, 22:53Z). Code on the pod = git archive 7cadce8 (1,475 files). CONFIG,
adapters, runs/D1 and the iris-lean@w1 snapshot copy and source checksums (as of 08:46Z) all match. The pilot outputs are
75 files, all of which parse: 1,000 statements per stage and 80 + 228 proofs. The step 0 gens hold 11,232 samples, which is
the count pace.json recorded before the outage. The check jobs (6,601) and check_gt (complete, 1,156 rows) are whole. No .tmp
files were left. Nothing was missing or damaged, and nothing was generated again.
Finished files were copied to pop-os and re-verified against recover/saved.sha256.

Run again, CPU only (no GPU, no generation, no training):
- step 0 n2_check on the saved jobs. The output being written at 15:50Z (5,463 rows) was treated as incomplete and kept as
  recover/step0_check_rows.partial_1550.jsonl.gz. Run 2 (23:01Z, 8 workers) died in the 23:09Z restart (3,857 rows, kept).
  Run 3 (23:23Z, 4 workers) was stopped by me at 3,988 valid rows when the container hit its limit. It was resumed per job
  (the checker's own resume) at 23:32Z with a watchdog (scripts/pod/replwatch.sh) that kills any REPL over 12 GiB. n2_check
  records such a job as repl_crash, a non-pass under its existing rule. The run completed at 23:37:51Z: 6,601/6,601 rows.
  The watchdog killed 12 REPLs (recover/replwatch.log).
  Check: on the 5,463 jobs that the 15:50Z run had also checked, 137 results differ. Only one of them involves a pass
  (prefix_timeout before, pass now). The rest are load-dependent prefix timeouts. So pass verdicts are stable across runs.
- step 0 report (README command) and per-stage numbers (scripts/step0_per_stage.py, run_step0's own functions).
- pilot forensics: parse 3/4/5, elab 4, canary 3/4/5, proof 3/4 and sample. These were lost at 15:50Z and rerun at
  23:11-23:29Z. pace.json and elab 3/5 had finished (atomic writes) before the outage and were kept.

## Pilot (stages 3, 4, 5 = iris-lean@w1, clean@w1, capless-lean@w2)

| stage | proposals | passed statement filters | attempts | proved | accepted | yield /1000 |
|---|---|---|---|---|---|---|
| 3 | 1000 | 20 | 80 | 0 | 0 | 0 |
| 4 | 1000 | 57 | 228 | 0 | 0 | 0 |
| 5 | 1000 | 0 | 0 | 0 | 0 | 0 |
| pooled | 3000 | 77 | 308 | 0 | 0 | 0 |

Verdict by the fixed rules (70 pooled, 35 per stage): **STOP** (stages 3, 4, 5 below). GPU: 0.880 h of 2.0 (0.410 h on
49d55a3, stage 3), 0 accepted per GPU-hour. The reader sheet (pilot/reader_sample.json) is empty, because nothing was accepted.

Losses at each filter (pilot/report.json; by seed in forensics/summary.json):
- stage 3: no single theorem statement 536, does not elaborate 226, no new constant 90, duplicate 68 + 21 + 13,
  L-c 26, kept 20.
- stage 4: does not elaborate 712, no single theorem statement 109, duplicate 53 + 28 + 23, L-c 11, no new constant 7,
  kept 57.
- stage 5: no single theorem statement 889, does not elaborate 85, no new constant 21, L-c 5.

Canaries (forensics/canary.stage*.json; the run's canary.stage*.json):

| stage | trivial caught | copies caught | dream canaries caught | real theorems with their own proofs passed |
|---|---|---|---|---|
| 3 | 10/10 | 10/10 | 3/3 | 5/7 (2 refused by L-e: proof uses Iris.BI.and_comm) |
| 4 | 10/10 | 10/10 | 3/3 | 5/6 (Keccak256 soundness: non-standard axiom) |
| 5 | 10/10 | 10/10 | 3/3 | 5/7 (2 "proof fails": TBinding.trename_id, WellScoped.subset) |

On the recheck each real theorem gets the same verdict as in the run.

## Where the pilot's zero comes from (forensics, saved outputs only)

Structure checks: the parse kinds sum to 1,000 per stage, and the seeds rebuilt from the run match the run's declarations
(0 mismatches). parse_statement reproduces the run's "no single theorem statement" exactly (0 disagreements out of 3,000).
The Lean environment probes pass before and after each recheck.

1. **Every seed is a definition.** All 1,000 seed declarations in every stage are non-theorems: stage 3 def 560, class 224,
   instance 88, inductive 72, abbrev 36, structure 20; stage 4 def 844, instance 84, structure 52, inductive 12, class 8;
   stage 5 def 652, inductive 348. The prompt shows the seed in a lean4 block under "# Declaration:". In capless the seed is
   often a Prop-valued `def ... := by sorry` (a lemma written as def, with its proof cut by the view).
2. **The model mostly re-states the seed.** Proposals that just re-state the seed declaration number 361 in stage 3,
   75 in stage 4 and 862 in stage 5. In stage 4, another 205 of the 712 "does not elaborate" are theorems whose type is not a
   proposition (the type of a def). Altogether 1,511 of 3,000 proposals are lost this way. Other losses: in stage 3,
   136 answers were cut off at 6,144 tokens and some seeds are tactic meta-code (TacticM defs). In stage 4 the rest of the
   elaboration losses are ordinary errors: 185 type mismatches, 94 syntax errors, 63 function expected, 48 instances,
   46 fields and 26 unknown identifiers.
3. **The proofs fail on their own merits.** None of the 308 proof attempts passes on recheck. The failures are tactic
   failures (105), type mismatches (62), syntax errors (38 + 7 cut off), unsolved goals (24) and unknown identifiers
   (28 + 1), with no checker false negative found. For comparison, step 0's P arm solves 1.9 %, 2.0 % and 0.0 % of real
   held-out theorems in the same stages (3, 4, 5), so at 4 attempts per statement a zero is the expected result.
4. A setup defect on the proof side: the stage 5 proof check refuses 2 of 7 real capless theorems with their own proofs, both
   in the run and on recheck. It does not cause the zero, because no statement reached that point in stage 5.

**Attribution (one sentence):** the pilot's zero at the statement step comes mostly from our own setup: every seed was a
definition, and the model re-stated it or gave it a non-Prop type in 1,511 of 3,000 proposals. The zero at the proof step
(0 of 308, confirmed on recheck) matches the prover's roughly 2 % solve rate on real theorems and is not a checker artefact.

Correction of my own tool: forensics.ekind's "parse error" rule matched "expected " inside "is expected to have type", so it
counted many type mismatches as parse errors. forensics/summary.json reclassifies the saved first errors with fixed-order
rules (scripts/popos/forensics_summary.py), and the numbers above use that reclassification. The raw kinds are kept in the
elab.*/proof.* files. The 10 rejected proposals and 10 failed attempts per stage are in forensics/samples.json.

## Step 0 (incomplete: GPU limit; stages 2-5 only)

Generation stopped at the 2.1 GPU-h limit (7,560 s, rc 3) during stage 6, and stage 8 was never generated. Per answer 3 the
CPU part ran on stages 2-5: 234 of 296 items, 11,232 samples, 6,601 distinct candidates checked. The checker canary (gt,
1,156 rows) has no problems. **Verdict: none: run not complete** (step0/report.json).

| | items | P | H | H_curated | H-P [95 % CI] | H_curated-P | H_curated-H |
|---|---|---|---|---|---|---|---|
| stages 2-5 | 234 | 1.92 | 1.28 | 2.56 | -0.64 [-3.03, 0.98] | +0.64 [-1.95, 2.48] | +1.28 [0.52, 2.12] |
| without iris-lean@w1 | 129 | | | | -0.39 [-3.20, 2.63] | +1.16 [-1.91, 4.69] | +1.55 [0.37, 3.02] |
| 2 lfrp@w1 | 15 | 6.67 | 0.00 | 0.00 | -6.67 [-28.6, 0.0] | -6.67 [-28.6, 0.0] | 0.0 |
| 3 iris-lean@w1 | 105 | 1.90 | 0.95 | 1.90 | -0.95 [-6.67, 0.0] | 0.0 [-6.67, 1.11] | +0.95 [0.0, 1.11] |
| 4 clean@w1 | 75 | 2.00 | 1.33 | 2.00 | -0.67 [-4.27, 4.17] | 0.0 [-2.94, 4.41] | +0.67 [0.0, 1.83] |
| 5 capless-lean@w2 | 39 | 0.00 | 2.56 | 6.41 | +2.56 [0.0, 5.71] | +6.41 [0.0, 12.5] | +3.85 [0.0, 7.41] |

Percent of items solved (mean over the 2 training seeds; an item counts as solved by a seed if any of its 8 samples passes).
The intervals in the table are by module, using the design's module-clustered bootstrap.
The same bootstrap by theorem (each item its own cluster) gives: H-P -0.64 [-2.56, 1.07] over stages 2-5 and
-0.39 [-3.10, 2.33] without iris-lean@w1; H_curated-P +0.64 [-1.50, 2.78] and +1.16 [-1.94, 4.26]; H_curated-H
+1.28 [0.21, 2.56] and +1.55 [0.00, 3.49]. The per-stage intervals by theorem are in step0/report_per_stage.json. H minus P is not above 0 with or without iris-lean@w1, so on
these stages the design's go rule is not met. This is not a verdict, because the run is incomplete. Per-stage numbers are in
step0/report_per_stage.json.
Limits: 581 of the 6,601 candidates were not checked, because their file prefix timed out under load (counted unsolved; stage
5 has about 165 per arm out of 624). In addition, 21 got repl_crash and 12 prefix_crash. Per arm and stage:
step0/check_outcomes.json.

Why the limit was hit (forensics/pace.json): 0.673 s per sample against the planned 0.457. Model loading took about 44 s per
unit, about 1,163 s over 25 units, which was not in the plan. Small units (stages 2 and 5) run as a single call that lasts
as long as its longest (6,144-token) sample, giving 1.6-2.2 s per sample in stage 2 and 0.68-0.76 in stage 5. Stage 4 had
more cut-off samples (0.64-0.81 s). Stage 3 matched the plan (0.449-0.458). Prompt lengths (0.9k-3.2k tokens mean) do not
explain it.

## Files

pilot/ (all run outputs), step0/ (gens, prompts, cfg, logs, ledger, check rows + summary, check_gt, report, per-stage report,
check_outcomes; check/jobs.jsonl gzipped; the 3.4 GB merged model is not committed), forensics/ (outputs + logs of all
three passes + summary.json), preflight/ (preflight and checks logs on 49d55a3 and 7cadce8, snapshot prep sums), recover/
(integrity, sums, memory trace, watchdog log, partial rows, incomplete report of 23:29Z), scripts/pod and scripts/popos (every
script that ran), logs/, SHA256SUMS, recompute.sh.

# D1run: dream-ahead pilot and step 0 on the pod (t-2026-12-30-nsdt-fv-dream-pilot-run)

Code: START commit 7cadce8 (pilot stage 3 ran on 49d55a3; its prompts, run_pilot.py and common.py are identical in 7cadce8).
Config: nsdt_fv/d1/config.json sha256 f35e4069...f9de9 (= CONFIG.sha256). Model Qwen/Qwen3-1.7B with the N3 P/H adapters
(48/48 sha256 OK). Generator libraries: vllm 0.35.0, torch 2.14.0+cu130, transformers 5.25.1, peft 0.22.0. Seeds: pilot
training seeds 1, 2 and sample_seed 20261230; step 0 training seeds 1, 2 and bootstrap_seed 20261230 (10,000 draws); forensics
sample seeds 20261230+j and 20261230+100+j.
Lookup mode: **embedding-assisted** (bge-small through transformers, plus BM25) in the pilot and in step 0. Neither run was given
`--no-embed`, and both scripts refuse `--no-embed` outside stub runs (nsdt_fv/d1/run_pilot.py:247-255,
nsdt_fv/d1/run_step0.py:199-207); the commands are in scripts/pod/chain_s0.sh. Only the stub checks ran BM25-only.
`nsdt_fv/runs/D1run/recompute.sh` recomputes, from this directory, every number that is derived from the saved outputs
(reports, per-stage and sensitivity numbers, losses, timing, the prompt audit, the rerun comparison) and compares each with
the committed file. Lean verdicts themselves (check rows, canary and forensics rechecks) are read from the saved files and
their logs; recomputing them needs the snapshots and Lean.

## Read this first (answer 4)

The run is finished and cannot be repeated, so the order's U1 and U2 can no longer be met. Answer 4 replaced them with U1'
and U2', which ask that the two problems below be reported here, near the top. **Pilot: STOP by the fixed rules** (with what
that cannot tell us, below). **Step 0 gives no verdict and no evidence either way:** the run is incomplete (GPU limit, stages
2-5 only), human proof text leaked into some stage 4 prompts, and the bound on the watchdog's effect is not small, so its
effect cannot be called negligible. Every number marked *post hoc* was computed after the outputs had been seen.

### Limits changed after outputs were seen (U1')

The step 0 check (n2_check on the saved step 0 jobs) had to be rerun after the pod restarts, when the generation outputs and
part of the check outputs already existed. The final check rows were written under settings that differ from the committed
ones (README nsdt_fv/d1/README.md:64, `--workers 8`; n2_check.py's default C1_MEM_GUARD 0.6; no other memory limit):

| what changed | committed | used | rows it touches |
|---|---|---|---|
| per-REPL watchdog (scripts/pod/replwatch.sh) | none | kill any Lean REPL over 12 GiB, or the largest one when the container is above 85 % of 64 GiB; 12 kills (recover/replwatch.log) | rows 3,989-6,601 (resumed at 23:32:28Z); n2_check writes a killed job as repl_crash/prefix_crash |
| n2_check workers | 8 | 4 (scripts/pod/check3.sh, check4.sh) | all 6,601 final rows |
| C1_MEM_GUARD (checker's own REPL restart threshold) | 0.6 | 0.35 | all 6,601 final rows |
| Python interpreter for the reruns | pod's /opt/conda CPython 3.12 (gone after the restart) | conda-forge CPython 3.12.16 + overlay venv over ~/c2/venv's packages (scripts/pod/venv312.sh) | step 0 check, step 0 report and per-stage numbers, pilot forensics |

**Bound (post hoc), the watchdog only.** It covers the 28 rows that the resumed check wrote under the watchdog as
repl_crash (16) or prefix_crash (12). Counting all 28 as passes flips 25 item-seed-arm cells to solved, 20 of them in stage 5
(step0/report_sensitivity.json, `watchdog_ub`). Over stages 2-5: P 2.78, H 3.21, H_curated 5.13 %, H-P +0.43
[-1.94, +2.72], H_curated-P +2.35 [-0.30, +5.26] (by module); without iris-lean@w1: H-P +1.55 [-1.89, +5.86], H_curated-P
+4.26 [0.00, +9.60] by module and [+0.39, +8.53] by theorem. Against the measured H-P of -0.64, this bound is not small,
so the watchdog's effect cannot be called negligible.

**Not in the bound.** 581 of the 6,601 candidates were never checked, because their file prefix timed out (counted as
unsolved; about 165 per arm out of 624 in stage 5). The bound does not include them, and the change of workers and
C1_MEM_GUARD, which can change how many prefixes time out, has no bound. The only comparison is post hoc: on the 5,463 jobs
that the 15:50Z run (8 workers, no watchdog) also checked, 137 results differ, one of them involving a pass
(recover/check_rerun_diff.json).

Also different from the committed settings, decided before the outputs concerned existed (answers 2 and 3): the pilot and step
0 ran with C1=~/d1/c1env and their own snapshot copy ~/d1/snap, in which Std.Tactic.{Omega,LibrarySearch,Simpa} were built
(answer 2, before any pilot output); pilot stage 3 ran on 49d55a3 and the rest on 7cadce8; step 0 was checked and reported on
stages 2-5 only, after its generation stopped at the limit (answer 3). After outputs were seen I also corrected my own
forensics tool's error classifier (section "Where the pilot's zero comes from"); it touches failure kinds, not verdicts.

### Human proof text in prompts (U2')

How it was found: reviewer.astra found it in review 1; scripts/prompt_proof_audit.py then checked every prompt sent in both
runs (forensics/prompt_proof_audit.json; rule in the file: any Lean proof other than `by sorry` in the user message, after
removing comments, docstrings and strings, including getElem proof arguments `]'(...)`).

| run, stage | prompt records with proof text | items / samples affected |
|---|---|---|
| step 0, stage 2 lfrp@w1 | 0 of 90 | none |
| step 0, stage 3 iris-lean@w1 | 0 of 630 | none |
| step 0, stage 4 clean@w1 | **158 of 450** | **36 of 75 items** (any arm; 32 in the declaration list, 7 in the file part); 1,264 of 3,600 samples |
| step 0, stage 5 capless-lean@w2 | 0 of 234 | none |
| step 0, stage 6 (only s1.P generated) | 0 of 16 | none |
| step 0, stage 8 | not generated | |
| pilot, stage 3 iris-lean@w1 | 0 of 270 | none |
| pilot, stage 4 clean@w1 | **49 of 307**: 39 of 250 proposal prompts, 10 of 57 proof prompts | 156 of 1,000 proposals, 40 of 228 proof attempts |
| pilot, stage 5 capless-lean@w2 | 0 of 250 | none |

The text is proof terms inside the statements of other declarations, e.g. `have h : n * m + m = (n + 1) * m := by simp
[add_mul]`, `]'(by rw [v.size_toArray]; exact h)`, `by norm_num`. None is in an item's own formal statement. The
reviewed view (7cadce8) removes proofs after `:=` but keeps proof terms that are part of a type; the prompt canary plants
only whole embedded proofs, so it did not catch this. Not patched.

Numbers without those items (post hoc, step0/report_sensitivity.json `no_leak`): step 0 over 198 items, P 2.27, H 1.01,
H_curated 2.53 %, H-P -1.26 [-4.35, +0.25] by module ([-3.28, +0.51] by theorem); without iris-lean@w1 (93 items) P 2.69,
H 1.08, H_curated 3.23 %, H-P -1.61 [-4.69, +1.45]. Pilot: what was seen is that stages 3 and 5 had no proof text and gave
0 accepted, and stage 4 had it in 49 of 307 records and gave 0 accepted; without the affected stage 4 prompts it is still
0 accepted.

### What the pilot's STOP cannot tell us

All 3,000 seed declarations were definitions (def, class, inductive, ...), not theorems, so the zero at the statement step
is mostly our own setup. The STOP does not show that the model cannot invent usable theorems.

### What a next run would need (not done here; Ben and andy decide)

1. A view that also removes proof terms inside statements (`have ... := by`, getElem bound proofs `]'(...)`), or replaces
   them with `sorry`.
2. A prompt check before any GPU use that would have caught the leak: run scripts/prompt_proof_audit.py (or its rule) on the
   stub prompts of every stage and refuse to start on any hit, and extend the prompt canary to plant proof terms inside
   types, not only whole embedded proofs.
3. Pilot seeds that are theorems (or a prompt that forbids re-stating the seed).
4. A step 0 check whose memory limit and worker count are set before the run and kept, so that no setting changes after
   outputs exist.

## Changes after review 1 (reviewer.astra, of 6aa5443)

1. U2 does not hold: human proof text was in stage 4 (clean@w1) prompts. Reported in "Human proof text in prompts (U2')"
   above, with an audit of every prompt sent (scripts/prompt_proof_audit.py) and the numbers without the affected items.
2. U1 does not hold: the recovery check ran under a memory watchdog (12 GiB per REPL, 85 % of the container) that the order
   did not provide for, plus 4 workers and C1_MEM_GUARD 0.35 instead of 8 workers and 0.6. Reported in "Limits changed after
   outputs were seen (U1')" above, with the bound.
3. The pooled P, H and H_curated rates without iris-lean@w1 are in the table (1.94, 1.55, 3.10 % over 129 items).
4. recompute.sh now rebuilds the timing numbers from gens, configs, prompts, ledgers and generator logs
   (scripts/pace_recompute.py), and the "1,163 s of model loading" claim is corrected: 1,053.6 s outside generation calls in
   the 24 completed units, and 109.4 s that is the whole interrupted stage 6 unit.
5. Corrected statements: the step 0 stub check finished at 10:33:31Z, not by 10:25Z; the snapshot checks failed in the 22:53Z
   integrity check and passed at 23:18Z; the rerun transitions are listed in full.
6. The lookup mode is stated above.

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
adapters and runs/D1 checksums match. **The two snapshot checks failed in that integrity check** (sums_snap_copy_vs_0846 and the
source check, rc 1, "No such file or directory": sha256sum ran in the wrong directory). They were rerun with
scripts/pod/snapcheck.sh and passed at 23:18:45Z (iris-lean@w1 copy) and 23:18:47Z (shared source), recover/snapcheck.txt.
So the snapshot was verified after the reruns had started (step 0 check 23:01Z, forensics 23:11:50Z), not before. The reruns
only read the snapshot, and its sums at 23:18Z equal those of 08:46Z. The pilot outputs are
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
  Check (recover/check_rerun_diff.json, scripts/compare_check_runs.py): on the 5,463 jobs that the 15:50Z run had also
  checked, 137 results differ: prefix_timeout -> fail 111, fail -> prefix_timeout 10, fail -> prefix_crash 6,
  prefix_crash -> prefix_timeout 4, prefix_timeout -> repl_crash 2, prefix_crash -> fail 1, prefix_timeout -> pass 1,
  prefix_timeout -> prefix_crash 1, repl_crash -> prefix_crash 1. Only one involves a pass (Capless.CBound.crename_id,
  prefix_timeout before, pass now). On the 3,857 jobs of the 23:09Z run, 197 differ (182 prefix_timeout -> fail,
  11 fail -> prefix_timeout, 3 fail -> prefix_crash, 1 timeout -> fail), none involving a pass.
- **This changed the checking conditions after outputs existed.** The final run used 4 workers, C1_MEM_GUARD 0.35 (rows 1
  to 6,601) and, from row 3,989 on, the watchdog that killed 12 REPLs. Config checksums do not show this, because these
  settings are outside config.json. What changed, the rows and the bound: "Limits changed after outputs were seen (U1')" above.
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

Verdict by the fixed rules (70 pooled, 35 per stage): **STOP** (stages 3, 4, 5 below). What it cannot tell us: every seed
was a definition, not a theorem, so the zero at the statement step is mostly our own setup, and it does not show that the
model cannot invent usable theorems. GPU: 0.880 h of 2.0 (0.410 h on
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
| without iris-lean@w1 | 129 | 1.94 | 1.55 | 3.10 | -0.39 [-3.20, 2.63] | +1.16 [-1.91, 4.69] | +1.55 [0.37, 3.02] |
| 2 lfrp@w1 | 15 | 6.67 | 0.00 | 0.00 | -6.67 [-28.6, 0.0] | -6.67 [-28.6, 0.0] | 0.0 |
| 3 iris-lean@w1 | 105 | 1.90 | 0.95 | 1.90 | -0.95 [-6.67, 0.0] | 0.0 [-6.67, 1.11] | +0.95 [0.0, 1.11] |
| 4 clean@w1 | 75 | 2.00 | 1.33 | 2.00 | -0.67 [-4.27, 4.17] | 0.0 [-2.94, 4.41] | +0.67 [0.0, 1.83] |
| 5 capless-lean@w2 | 39 | 0.00 | 2.56 | 6.41 | +2.56 [0.0, 5.71] | +6.41 [0.0, 12.5] | +3.85 [0.0, 7.41] |

Percent of items solved (mean over the 2 training seeds; an item counts as solved by a seed if any of its 8 samples passes).
The intervals in the table are by module, using the design's module-clustered bootstrap.
The same bootstrap by theorem (each item its own cluster) gives: H-P -0.64 [-2.56, 1.07] over stages 2-5 and
-0.39 [-3.10, 2.33] without iris-lean@w1; H_curated-P +0.64 [-1.50, 2.78] and +1.16 [-1.94, 4.26]; H_curated-H
+1.28 [0.21, 2.56] and +1.55 [0.00, 3.49]. The per-stage intervals by theorem are in step0/report_per_stage.json. **Step 0 gives no verdict and no evidence either way:**
the run is incomplete, stage 4 prompts leaked human proof text, and the watchdog bound is not small (see the top of this
report). The table records what was measured; it is not evidence for or against H.
Limits: 581 of the 6,601 candidates were not checked, because their file prefix timed out under load (counted unsolved; stage
5 has about 165 per arm out of 624). In addition, 21 got repl_crash and 12 prefix_crash. Per arm and stage:
step0/check_outcomes.json.

Pooled rates are in step0/report_sensitivity.json ("rates"); the per-stage rates are in step0/report_per_stage.json.

**Watchdog bound (U1'; post hoc; the 28 crash rows only, not the 581 prefix timeouts).** Counting as passes all 28 rows that the resumed check wrote under the watchdog with repl_crash (16)
or prefix_crash (12), the most the watchdog can have changed, flips 25 item-seed-arm cells to solved
(step0/report_sensitivity.json, "watchdog_ub"; 20 of them in stage 5 capless-lean@w2). Then, over stages 2-5: P 2.78,
H 3.21, H_curated 5.13 %, H-P +0.43 [-1.94, 2.72], H_curated-P +2.35 [-0.30, 5.26]; without iris-lean@w1: H-P
+1.55 [-1.89, 5.86], H_curated-P +4.26 [0.00, 9.60] (by module). The bound is not small, so the watchdog's effect cannot be
called negligible. It is not narrowed: checking these 28 jobs again without the watchdog could take the shared pod down
again and could not give step 0 a verdict, so per answer 4 there is no rerun.

Why the limit was hit (forensics/pace.json and forensics/overhead.json, rebuilt by scripts/pace_recompute.py from the gens,
unit configs, prompts, ledgers and generator logs): 0.673 s per sample against the planned 0.457. In the 24 completed units,
1,053.6 s (43.9 s per unit) of ledger time lies outside the logged generation calls: model merge, engine start and load,
which were not in the plan. The remaining 109.4 s of ledger time is the whole interrupted stage 6 unit (step0.stage6.s1.P):
its engine finished initialising at 14:44:19Z and generation was stopped at the limit at 14:45:30Z (logs/step0.gen_exit),
before its first call finished. That time is unfinished generation, not loading overhead. (The previous version counted it
as loading and gave 1,163 s over 25 units; that was wrong.) Small units (stages 2 and 5) run as a single call that lasts
as long as its longest (6,144-token) sample, giving 1.6-2.2 s per sample in stage 2 and 0.68-0.76 in stage 5. Stage 4 had
more cut-off samples (0.64-0.81 s). Stage 3 matched the plan (0.449-0.458). Prompt lengths (0.9k-3.2k tokens mean) do not
explain it.

## Proof text in the prompts (details; summary in U2' above)

Reviewer.astra found clean@w1 human proof terms inside the "statements only" declarations of stage 4 prompts. An audit of
every prompt that was sent (scripts/prompt_proof_audit.py -> forensics/prompt_proof_audit.json) looks for any Lean proof
other than `by sorry` in the user message, after removing comments, docstrings and strings: `by <tactic>` and getElem
proof arguments `]'(...)`. English prose after "by" in lfrp's literate chapters is listed apart and not counted.

- Step 0 stage 4 (clean@w1): 158 of 450 prompt records hold human proof text, affecting **36 of 75 items** (any arm).
  32 items have it in the declaration list, 7 in the file part. The snippets are proof terms inside statements, e.g.
  `have h : n * m + m = (n + 1) * m := by simp [add_mul]` (toChunks_push, 44 records),
  `]'(by rw [v.size_toArray]; exact h)` (88 + 18 records), `by norm_num` (88 + 18 + 24), and
  `]'(Nat.mod_lt _ (Nat.pos_iff_ne_zero.mpr ...))` (96). None is in an item's own formal statement.
- Step 0 stages 2, 3, 5 and 6: none found. Pilot: stage 4 has 49 of 307 records with proof text (same kinds), stages 3
  and 5 none.
- The view removes proofs after `:=` but keeps proof terms that are part of a statement (a `have ... := by` inside a type,
  a getElem bound proof). The prompt canary plants only whole embedded proofs, so it did not catch this. This is a defect of
  the reviewed view code (7cadce8), and I have not patched it.

What was seen. Pilot: stages 3 and 5 had no proof text and gave 0 accepted; stage 4 had it in 49 of 307 records (156 of
1,000 proposals, 40 of 228 attempts) and gave 0 accepted. The STOP is the fixed rules' verdict on these outputs.
Step 0, post hoc, with the 36 affected stage 4 items removed (step0/report_sensitivity.json, "no_leak"): over 198 items,
P 2.27, H 1.01, H_curated 2.53 %, H-P -1.26 [-4.35, 0.25]; without iris-lean@w1 (93 items) P 2.69, H 1.08,
H_curated 3.23 %, H-P -1.61 [-4.69, 1.45], H_curated-P +0.54 [-3.12, 4.55] (by module). Because the exclusion was chosen after
the outputs were seen, these numbers are post hoc and are not a replacement result.

## Files

pilot/ (all run outputs), step0/ (gens, prompts, cfg, logs, ledger, check rows + summary, check_gt, report, per-stage report,
check_outcomes, report_sensitivity; check/jobs.jsonl gzipped; the 3.4 GB merged model is not committed), forensics/
(outputs + logs of all three passes + summary.json, pace.json, overhead.json, prompt_proof_audit.json), preflight/ (preflight and checks logs on 49d55a3 and 7cadce8, snapshot prep sums), recover/
(integrity, sums, memory trace, watchdog log, partial rows, check_rerun_diff.json, incomplete report of 23:29Z), scripts/pod and scripts/popos (every
script that ran), logs/, SHA256SUMS, recompute.sh.

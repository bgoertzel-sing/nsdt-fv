# D1: yield pilot and step 0 of the dream-ahead design

Status: built and dry-run on vm3 with a stub model. **Neither run has been started; both need approval.** No training code.

## What it is
- `view.py` redacted view of a stage; `lookup.py` statement-only lookup; `prompts.py` prompts and the guard on them
- `leak.py` L-a, L-b, L-d, L-e; `filters.py` L-c, duplicate, trivial, contradictory hypotheses, proof check; `canary.py` L-f and the filter canary
- `run_pilot.py`, `run_step0.py`; `common.py` GPU-hour limit, resuming; `stub_gen.py` stand-in for `c3/c3_gen.py`
- `leanfile.py` Lean on files (vm3), `leanrepl.py` N2's REPL (pod), `leanenv.py` imports and scope of a seed
- `config.json` sizes and stop rules, locked by `CONFIG.sha256`; `power/` the design's power simulation

## What the view cuts, and what L-a checks
- **Cut:** proofs of test theorems and of every other theorem; every `by` block inside other declarations; bodies of examples and of instances/defs of a Prop class; values of 40+ characters given as terms for a field that some declaration of the project fills with `by`.
- **Cut too, though not proofs:** data built with tactics (such as capless-lean's `FinFun.open`). The rule goes by syntax.
- **Kept:** `by` defaults under 40 characters in a signature, and term proofs outside the cases above.
- **L-a** searches every final prompt for test-theorem proofs, and for the start of each `by` block of 40+ characters read from the raw snapshot with separate code. It does not search for term proofs of other declarations.

## Definitions (also in `config.json`)
- **Proposal:** one sampled conjecture completion, parsed or not. All count in the denominator.
- **Attempt:** one sampled proof completion for a statement that passed every statement filter. Always 4 per statement.
- **Accepted dream:** a distinct statement that passed every filter and has at least one attempt the kernel accepts without `sorry`, on standard axioms, using no test theorem. It counts once. At most 3 per seed declaration and shape.
- **Yield:** accepted dreams per 1,000 proposals. **Pooled:** both training seeds of a stage are summed (duplicates removed across them), then stages 3, 4 and 5.

## Before the GPU part (pod, no GPU)
Paths: snapshots `~/c1/snap`, adapters `~/n3/run/adapters`, code `~/d1/nsdt_fv` (this branch). Run everything from `~/d1`, in one shell with these exports.
```
PY=~/c2/venv/bin/python
export C1=~/c1 C0=~/c0 HF_HOME=~/c2/hf PATH=~/.elan/bin:$PATH PYTHONPATH=~/d1/nsdt_fv/n2
(cd nsdt_fv/d1 && sha256sum -c CONFIG.sha256)
(cd ~/c1/snap/iris-lean@w1 && lake build Std.Tactic.Omega Std.Tactic.LibrarySearch Std.Tactic.Simpa)
$PY -m pip install -q --target ~/d1/pytest_lib pytest
PYTHONPATH=$PYTHONPATH:$HOME/d1/pytest_lib $PY -m pytest -q nsdt_fv/tests/test_D1.py
grep adapter_model nsdt_fv/runs/N3/pod_outputs.sha256 | sha256sum -c
for j in 3 4 5; do $PY nsdt_fv/d1/run_pilot.py --root ~/d1/dry$j --snapshots ~/c1/snap --answer-cap 6144 --stub --limit 8 --stages $j --lean repl; done
```
- **Std modules:** `lean.extra_imports` adds three Std tactic modules to iris-lean@w1 that the project itself doesn't import, so a normal build leaves them out and stage 3 stops with `Std/Tactic/Omega.olean ... does not exist`. The `lake build` line builds them. It writes only build output under `.lake`, but the snapshot is shared: ask its owner first.
- **pytest** is not in the venv. The `--target` line puts it in a directory of its own and leaves the venv unchanged; if `pip` is missing, any pytest of the same Python version on `PYTHONPATH` works.

The last line of the block is the test of everything marked untested below: full-size canaries with the real Lean REPL and a stub model. Each must end with `verdict: none` and leave `canary.stage<j>.json`. A refusal names what is missing; if a tactic is, add its import under `lean.extra_imports` in the config, renew `CONFIG.sha256`, and commit.

## The pilot (GPU, limit 2.0 hours)
```
nohup $PY nsdt_fv/d1/run_pilot.py --root ~/d1/pilot --snapshots ~/c1/snap --adapters ~/n3/run/adapters --answer-cap 6144 > ~/d1/pilot.log 2>&1 &
```
## Step 0 (GPU, limit 2.1 hours)
If the pilot is running from `~/d1`, unpack this commit into another directory (say `~/d1s0`), and use that directory for the working directory, `PYTHONPATH` and `--root`. Don't replace code under a running pilot.

First the stub run, no GPU, in a new root:
```
CUDA_VISIBLE_DEVICES= $PY nsdt_fv/d1/run_step0.py gen --root ~/d1s0/dry0 --stub --snapshots ~/c1/snap --answer-cap 6144 --obligations ~/c1/stream/obligations.jsonl
$PY nsdt_fv/d1/run_step0.py jobs --root ~/d1s0/dry0 --stub
$PY nsdt_fv/d1/run_step0.py report --root ~/d1s0/dry0 --stub
```
It must print `stage 2: done` to `stage 8: done`, and the report must say 296 items and `verdict: none: stub run`. `jobs --stub` invents the check results, so the percentages mean nothing.

**clean@w2** contains the benchmark's own `SourceSinkPath.lean` in the repository root (`build_repo.sh` copies `build_config/clean/` there), while the task file names its module `Clean.Utils.SourceSinkPath`. The view searches such obligations in every file, by hash and then by qualified name, and cuts them like all others. An obligation whose short name occurs in the view but can't be located still stops the run.

Then the run:
```
S="$PY nsdt_fv/d1/run_step0.py"
$S gen --root ~/d1/step0 --snapshots ~/c1/snap --adapters ~/n3/run/adapters --answer-cap 6144 --obligations ~/c1/stream/obligations.jsonl
$S jobs --root ~/d1/step0 --items ~/n2/prep/items.json
python3 nsdt_fv/n2/n2_check.py --jobs ~/n2/prep/gt_jobs.jsonl --out ~/d1/step0/check_gt --workers 8
python3 nsdt_fv/n2/n2_check.py --jobs ~/d1/step0/check/jobs.jsonl --out ~/d1/step0/check --workers 8
$S report --root ~/d1/step0
```
Arms: P, H, and H with its curated training context. All three see the redacted file text, on whole theorems only (296 items). H on N3's own prompts needs no GPU: it is in `runs/N3/outcomes.jsonl.gz`.

## Expected time
| Part | GPU | Lean (CPU, one process) |
|---|---|---|
| Pilot | at most 1.90 h (15,000 samples at N3's 0.457 s); limit 2.0 h, model loading included | at most about 4.8 h for the filters, plus about 0.7 h for proof checks |
| Step 0 | 1.80 h (14,208 samples); limit 2.1 h | about 0.9 h if every sample is a distinct candidate, less with 8 workers |

- Filters: a statement that passes them all took 5.8 s of Lean time on iris-lean@w1 on vm3, imports excluded (23 calls, `runs/D1/timing3.log`). 4.8 h is 3,000 such statements; most proposals should drop out earlier. The design allowed 1.7 h.
- Proof checks use N3's 0.22 s per check. An attempt that passes takes three calls.
- Stages 4 and 5 are unmeasured. Read the real pace from the dry run before starting.
- The pilot alternates between GPU and Lean in one process, so the GPU sits idle during the Lean parts. Idle time isn't charged to the ledger, but a rented pod would bill it.

## Outputs, stopping, resuming
- Everything is under `--root`: `report.json` (yield, losses per filter, verdict), `canary.stage*.json`, `statements.*`, `proofs.*`, `gens/`, `logs/`, `gpu_ledger.json`. For the reader: `reader_sample.json` (statements only); keep `reader_key.json` from them.
- Stop: `touch <root>/STOP`. It stops before the next generation unit or statement. Remove the file and rerun the same command to continue. To stop at once, kill the process; finished chunks and rows are kept.
- The GPU limit counts wall time of the generator, model loading included, over all sessions. At the limit the generator is killed and the exit code is 3. Don't delete `gpu_ledger.json`.
- Verdict rules: stop if the pooled yield is under 70, a stage is under 35, or the reader finds more than 6 of 60 trivial or restated. Step 0: go only if H-P is above 0 with and without iris-lean@w1.

## Not tested until the pod
Each is tested by the command named, before any GPU use. "Dry run" is the `--lean repl` loop above.

| Part | State on vm3 | Command on the pod |
|---|---|---|
| `leanrepl.py` (N2's REPL) | untested, no REPL build here | dry run |
| Filters, L-c, L-e and canaries on stages 4 and 5 | untested, only iris-lean@w1 (stage 3) was built here | dry run |
| `grind`, `aesop` as triviality tactics | not available in Lean 4.6 (stage 3), so never run | dry run; `stage<j>.info.json` lists the tactics used |
| Lookup with embeddings on the pod | tested here on the CPU with transformers 5.25.1; needs `BAAI/bge-small-en-v1.5` at revision 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a in the pod's cache | dry run (embeddings are on unless `--no-embed`) |
| Adapter files | untested, not here | the `sha256sum -c` line above |
| Step 0 curated context from `obligations.jsonl` | untested, file not here (stub used names found in the proofs) | the stub run under Step 0 |
| `n2_check.py` on step 0's jobs | unchanged N2 code, not run here | the `gt_jobs.jsonl` line, before the `gen` line |
| `c3_gen.py` with these configs | unchanged C3 code, needs the GPU | first unit of the run; watch `logs/` |

## Dry-run evidence
`runs/D1/` (stub model, real Lean, stage 3 only): `pilot_proof_half/` planted statements and proofs through the whole pilot, `pilot_full_canary/` the full-size canaries, `step0_stub/` all 296 items with invented check results, `resume.log`, `tryleak_final.log` (L-a and L-b on the six views), `absent.log` (how many obligations of each view were located by hash, by name, or are not in the snapshot), `sourcesinkpath_leak.log` (the 8 obligations of `SourceSinkPath.lean`: cut from the view, searched for in the stage 8 prompts, and refused when planted), `f1count_before.log` and `f1count_after.log` (`by` blocks of 40+ characters left in non-theorem declarations of each view, before and after they were cut), `timing3.log`, `tryprompts_emb.log` and `step0_emb.log` (the leak checks on the pilot prompts of stages 3-5 and on the step 0 prompts, built with the lookup embeddings on), `embcheck.log` (the lookup's embeddings against the model's ONNX export, and on a real view), `tryprompts_emb.log` and `step0_emb.log` (prompts and leak checks with embeddings on; the other dry runs used `--no-embed`), `power_whole.log`. Yields and percentages in these files mean nothing. Check with `cd nsdt_fv/runs/D1 && sha256sum -c SHA256SUMS`.

## Power figures
`python nsdt_fv/d1/power/power_whole.py` prints `whole ... power half 0.90` (about a minute, CPU).

## Credit
Generator, prompt format and lookup: Ben Goertzel's C2/C3 notebooks through `c2/` and `c3/`; checker: C1/N2 (`n2/n2_check.py`, leanprover-community/repl); adapters and outcomes: N3. The projects' sources are not copied here.

# C2 on the JupyterHub pod (plan 8.2 C2, gate G1; test T8)

Pod port of Ben Goertzel's `C2_colab_v2.ipynb` (order t-2026-12-19-nsdt-fv-c2). Everything runs under `/home/jovyan/c2`
on the pod (one RTX 3090, 24 GB; 12-CPU quota; 64 GiB cgroup; 200 GB volume). The repository receives numbers, hashes
and times (`nsdt_fv/runs/C2/`); prompts, generations, check rows and adapters stay on the pod (paths and checksums in
`runs/C2/pod_outputs.sha256`, `runs/C2/adapters.sha256`).

| script | from the notebook | what it does |
|---|---|---|
| `c2_install.sh` | Drive/GPU/installs cell | venv `~/c2/venv` with vLLM (brings torch, transformers), peft, rank_bm25 |
| `c2_extract.py` | `c1_extract.py` cell, unchanged | Lean source declaration parser: snapshot index for context; parsing of model answers |
| `c2_lib.py` | `c2_lib.py` cell | Appendix D prompt in the Kimina format, curated and retrieved (BM25 + bge-small, reciprocal-rank fusion) context, proof-only extraction, B6 target. Pod-port changes are listed in its docstring |
| `c2_embed.py` | `c2_embed.py` cell, unchanged | bge-small-en-v1.5 embeddings of every snapshot declaration and every test/wake statement |
| `c2_prep.py` | "stream, indexes, retrieval, prompts" cell | prompts for the 523 test obligations (both modes) and the 2,068 wake obligations (both variants); LeanHoldoutGuard over every training example (rule L1) with positive controls and an exact-containment search; known-answer canary jobs |
| `c2_gen.py` | `c2_gen.py` cell, unchanged | 8 samples per prompt (temperature 0.6, top-p 0.95, 8,192 new tokens, prompts fitted to 4,096 tokens), chunks of 64 prompts, resumable by prompt id; vLLM, transformers fallback |
| `c2_train.py` | `c2_train.py` cell | B6: LoRA r=32, alpha 64, dropout 0.05 on all attention and MLP projections; lr 1e-4, 2 epochs, max 5,120 tokens; batch 2 x 8 accumulation (the notebook's 20-35 GB profile); loss on the target only; one prompt variant drawn per example and epoch; adapter saved after every epoch (and kept per epoch, pod port) |
| `c2_check.py` | replaces the notebook's checker | C1's fast checker (`c1/c1_check.py`) with a `cand` kind: C1's statement, the model's proof, the model's helper lemmas before it, in the environment just before the declaration; 300 s per candidate; P=8 |
| `c2_units.py` | "checks", "metrics, gate G1, report" cells | check jobs per unit (distinct candidates), status, best base, report (per stage, stage average, pooled, trivial/non-trivial, G1 with a stage-stratified paired bootstrap over obligations, 10,000 resamples) |
| `c2_queue.sh` | "units" cell | GPU queue with done markers: prep, downloads (+ base hashes, T8), B0/B1 for the three bases, then B6 best base first |
| `c2_checkloop.sh` | background checker | canary first, then every unit's candidates as chunks arrive |
| `c2_final.sh` | report writer | final report and checksums into `~/c2/commit` |

Re-scoped run (chief of staff, 2026-12-19): `c2_scope.py` draws a stratified 160-obligation sample of the 523 (seed 0)
into `/home/jovyan/c2s`, `c2_scoped_queue.sh` runs the frozen arms there with a per-sample budget (`c2s/budget.json`:
2,048 reasoning + 1,024 answer tokens, budget forcing in `c2_gen.py`), and the check loop, report and final step take
`C2=/home/jovyan/c2s`. Results: `runs/C2/scoped160/`; the paused full run: `runs/C2/full523_paused/`; report
`nsdt_fv/reports/C2.md`.

pop-os side: C0's `jhssh.sh`, `podup.sh`, `podwatch.sh` and `keepalive.sh` (`nsdt_fv/c0/`).

Credit: the C2 design and most of the code are Ben Goertzel's notebook `C2_colab_v2.ipynb` (Section 8.2 of plan v0.1).
Models: AI-MO Kimina-Prover-RL-1.7B and -0.6B, Qwen3-1.7B (Qwen team), BAAI bge-small-en-v1.5 (all from Hugging Face,
public weights). Libraries: vLLM, PyTorch, Hugging Face transformers and peft, rank_bm25. Checker: C0/C1's fast checker
on leanprover-community/repl (Apache-2.0); VeriSoftBench (utopia-group/VeriSoftBench @ 8f5e8b36, MIT); Lean 4, Lake,
Mathlib (Apache-2.0); the four development repositories (clean MIT, iris-lean Apache-2.0, lean-formal-reasoning-program
MIT, capless-lean MIT).

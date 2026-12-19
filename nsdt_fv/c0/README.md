# C0 on the JupyterHub pod (plan 8.2, tests T5 and T6)

Scripts that ran C0 on the pod (one RTX 3090, a cgroup quota of 12 CPUs and 64 GiB, a 200 GB PVC at /home/jovyan).
All state stays under `/home/jovyan/c0` on the pod. Only numbers and hashes come back, in `nsdt_fv/runs/C0/`.

pop-os side:
- `jhssh.sh`: runs ssh to the pod (alias `jh`) over one multiplexed connection and retries a failed connect.
  The gateway's TCP connect sometimes times out.
- `podup.sh`: the pod-up check. The pod must answer and `nvidia-smi` must run. Exit 2 means the pod is gone (block
  for andy). Run by hand as a `pre-step` check once in rev 1 (20:19Z, after the builds had started) and before each
  rev-2 run; during long jobs `podwatch.sh` calls it every 15 minutes, and that watch is what covered rev 1.
- `keepalive.sh`: keep-alive method (b). Once a minute it runs `ka_jupyter.py` inside the pod.

pod side (copied to `~/c0/bin`):
- `last_activity.py`: reads the hub's `last_activity` (user and named server) with the server's own token, which is
  never printed. The token is `JUPYTERHUB_API_TOKEN` (or `JPY_API_TOKEN`) from the environment, or else from the
  single-user server's process environment (`/proc/<pid>/environ`); the request is GET `<JUPYTERHUB_API_URL>/users/<user>`.
  Used by `ka_jupyter.py` (`token`, `get`) and run on its own for the method (a) readings. (Committed in rev 2; rev 1
  omitted it.)
- `sweepstat.sh`: prints one status line per fast-checker run (progress or summary). Monitoring only.
- `ka_jupyter.py`: makes one authenticated GET `api/contents` on the pod's own Jupyter server, then reads the
  server's and the hub's `last_activity`.
- `launch.sh`, `killmatch.sh`: start a job detached (setsid, its own log) and kill by pattern without matching the
  caller.
- `c0_build.sh`: VeriSoftBench's `scripts/build_repo.sh --clone` per repository. On failure, or for a clone left
  unfinished, it resumes in place: `prefetch_revs.py`, `lake exe cache get`, then `lake build`. It writes done
  markers and appends rows to `build_times.csv`.
- `prefetch_revs.py`: makes every pinned dependency rev in `lake-manifest.json` present. It retries git and
  fetches off-branch revs by SHA. It changes no rev.
- `c0_build_capped.sh`: the timed build with a wall-clock cap (lean-mlir's 30-minute test).
- `c0_patches.sh`: the benchmark's post-build patches (`scripts/docker_repo_patches.sh`) for one repository.
- `c0_repl_setup.sh`: builds leanprover-community/repl once per repository, on that repository's toolchain.
- `c0_queue.sh`: runs patches, then the capped lean-mlir build, then T5. Each step is skipped when its marker
  exists.
- `vsb_local.py`: VeriSoftBench's own checker (`core/lean_interface.py` in Docker mode). Its four Docker helpers
  are mapped to the local filesystem.
- `c0_t5.py`: T5 through `verify_ground_truth.verify_one`. It is resumable and writes one line per task.
- `c0_fast.py`: the fast checker with cached prefix environments, used for T6 and throughput. See its docstring for
  the verdict categories. Rev 2 adds `--tasks`/`--kinds` (pilot runs), the `prefix_error` and `axioms_unresolved`
  flags, and a done marker only for complete runs.
- `c0_split.py`: the prefix/tail split used by `c0_fast.py` (rev 2): attributes, comments, `... in` command
  modifiers and an unclosed `mutual` block go into the tail. Unit test: `nsdt_fv/tests/test_C0_split.py`.
- `c0_queue_r2.sh`: the rev-2 rerun (pilot, `final8_r2`, `t6a_r2`, `t6b_r2`, collect).
- `c0_collect.py`: gathers the numbers (no proof or error text) for `nsdt_fv/runs/C0/`.

Credit: VeriSoftBench (utopia-group/VeriSoftBench @ 8f5e8b36, MIT) for the checker, build scripts and patches that
these scripts call or copy. leanprover-community/repl (Apache-2.0) for the REPL. Lean 4, Lake, elan and Mathlib
(Apache-2.0).

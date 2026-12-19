"""C1 (order t-2026-12-19-nsdt-fv-c1): development stream, hold-out guard on the real stream, data card, T7.

Runs on the pod next to the extraction outputs (~/c1/out) and the snapshots (~/c1/snap); proof texts stay there.
What it writes for the repository (--commit-dir) holds ids, hashes and counts only.

  python -m nsdt_fv.eval.c1 stream   # obligations from the extraction -> LeanStream; manifest; checker jobs
  python -m nsdt_fv.eval.c1 guard    # LeanHoldoutGuard on the real stream: wake/premise/nextstate/repair examples,
                                     # injected leaks (T3 on the real stream), L2 edges, benchmark checks (ISSUES 60)
  python -m nsdt_fv.eval.c1 card     # the data card (plan C1) per repository and window
  python -m nsdt_fv.eval.c1 t7       # T7 summary from the checker's rows
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import pickle
import random
import statistics
import subprocess
from pathlib import Path

from ..data.extract import (build_extracted_stream, definition_stats, sha256, snapshot_constants, snapshot_theorems)
from ..data.holdout import LEAN_HELD_OUT, LeakError, LeanHoldoutGuard, lean_proof_tokens
from ..data.stream import benchmark_statement, load_history, write_lean_stream
from .c1prep import run_t3, t3_summary

PKG = Path(__file__).resolve().parents[1]
REPOS = ["clean", "iris-lean", "lean-formal-reasoning-program", "capless-lean"]
if os.environ.get("C1_REPOS"):          # dry runs on a subset (pilot); the reported run uses all four
    REPOS = os.environ["C1_REPOS"].split(",")
C1 = Path(os.environ.get("C1", os.path.expanduser("~/c1")))
T7_N, T7_SEED = 200, 0


def load_tasks():
    with open(PKG / "bench" / "vsb" / "verisoftbench.jsonl") as f:
        return [json.loads(x) for x in f if x.strip()]


def windows_c1prep():
    w = json.load(open(PKG / "runs" / "C1prep" / "windows.json"))
    return {r["repo"]: r for r in w}


def gitfn_for(repo):
    g = C1 / "git" / repo

    def fn(name, first_commit, end_commit):
        short = name.split(".")[-1]
        rng = f"{first_commit}^..{end_commit}"
        r = subprocess.run(["git", "-C", str(g), "log", "--first-parent", "--reverse", "--format=%H", "-S", short,
                            rng], capture_output=True, text=True)
        if r.returncode != 0:
            r = subprocess.run(["git", "-C", str(g), "log", "--first-parent", "--reverse", "--format=%H", "-S",
                                short, end_commit], capture_output=True, text=True)
        out = r.stdout.split()
        return out[0] if out else None
    return fn


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, int(round(q * (len(xs) - 1)))))
    return xs[k]


def dist(xs):
    if not xs:
        return {"n": 0}
    return {"n": len(xs), "median": statistics.median(xs), "mean": round(statistics.mean(xs), 2),
            "p90": pct(xs, 0.9), "max": max(xs)}


# ----------------------------------------------------------------------------- stream
def cmd_stream(a):
    cd = Path(a.commit_dir)
    cd.mkdir(parents=True, exist_ok=True)
    wins = windows_c1prep()
    snaps, ext_stats, texts = {}, {}, {}
    for repo in REPOS:
        for x in wins[repo]["windows"]:
            sid = f"{repo}@w{x['window']}"
            ths, st = snapshot_theorems(C1 / "snap" / sid, C1 / "out" / sid)
            snaps[sid] = {"repo": repo, "commit": x["end_commit"], "window": x["window"], "end_date": x["end_date"],
                          "end_index": x["end_index"], "theorems": ths}
            ext_stats[sid] = st

    def file_text(sid, rel):
        k = (sid, rel)
        if k not in texts:
            texts[k] = (C1 / "snap" / sid / rel).read_text(errors="replace")
        return texts[k]
    hists = {r: load_history(str(PKG / "runs" / "C1prep" / "history" / f"{r}.json.gz")) for r in REPOS}
    tasks = load_tasks()
    # residual guard findings of the previous guard run (listed there) are dropped from the wake sets
    excl_path = C1 / "stream" / "guard_drop.json"
    drop = json.loads(excl_path.read_text())["drop_wake"] if excl_path.exists() and not a.fresh else []
    stream, details = build_extracted_stream(REPOS, snaps, hists, tasks, file_text,
                                             gitfns={r: gitfn_for(r) for r in REPOS}, drop_wake=drop)
    sd = C1 / "stream"
    sd.mkdir(exist_ok=True)
    info = write_lean_stream(stream, str(sd))
    with open(sd / "stream.pkl", "wb") as f:
        pickle.dump(stream, f)
    # manifest: ids and hashes, no text
    with gzip.open(cd / "stream_manifest.jsonl.gz", "wt") as f:
        for o in stream.obligations:
            f.write(json.dumps({
                "id": o["id"], "repo": o["repo"], "snapshot_id": o["snapshot_id"], "window": o["window"],
                "split": o["split"], "decl": o["decl"], "module": o["module"],
                "materializer": o.get("materializer"), "first_seen": o["first_seen"],
                "entered_commit": o.get("entered_commit", ""), "entry_source": o.get("entry_source", ""),
                "statement_sha256": sha256(o["statement"]), "proof_sha256": sha256(o.get("proof") or ""),
                "prefix_sha256": sha256(o["src_up_to_decl"]), "n_deps_project": len(o["deps_project"]),
                "n_deps_transitive": o["n_deps_transitive"], "dep_depth": o.get("dep_depth"),
                "benchmark_task_id": o.get("benchmark_task_id")}, sort_keys=True) + "\n")
    stages = [{"stage": i, "snapshot": sid, "end_date": end} for i, (sid, end) in enumerate(stream.stages, 1)]
    summ = {"stages": stages, "snapshots": stream.snapshots, "windows": stream.windows, "config": stream.config,
            "data_version": stream.data_version(), "n_obligations": len(stream.obligations),
            "n_edges": len(stream.edges),
            "by_split": {s: sum(1 for o in stream.obligations if o["split"] == s) for s in
                         ("wake", "test", "benchmark", "forward")},
            "extraction_stats": ext_stats, "window_details": details,
            "obligations_file_sha256": sha256((sd / "obligations.jsonl").read_text()),
            "pod_paths": {"obligations": str(sd / "obligations.jsonl"), "stream": str(sd / "stream.json")}}
    (cd / "stream_summary.json").write_text(json.dumps(summ, indent=1, sort_keys=True))
    # checker jobs: baseline over every wake/test obligation; T7 over a seeded sample of 200
    jobs = C1 / "jobs"
    jobs.mkdir(exist_ok=True)
    ws = [o for o in stream.obligations if o["split"] in ("wake", "test")]
    with open(jobs / "baseline.jsonl", "w") as f:
        for o in ws:
            f.write(json.dumps({"job": "b:" + o["id"], "kind": "baseline", "snapshot": o["snapshot_id"],
                                "file": o["file"], "prefix_len": o["prefix_len"], "statement": o["statement"]}) + "\n")
        # known-answer canaries through the same path (sanity gate 1), at the first obligation of each snapshot:
        # rfl closes the first statement; no tactic of the list closes the second (it is false)
        for sid in stream.snapshots:
            o = min((x for x in ws if x["snapshot_id"] == sid), key=lambda x: (x["file"], x["prefix_len"]))
            for tag, st in (("canary_true", "theorem nsdt_c1_canary_true : (2 : Nat) + 2 = 4"),
                            ("canary_false", "theorem nsdt_c1_canary_false : ∀ n : Nat, n + 1 = n")):
                f.write(json.dumps({"job": f"{tag}:{sid}", "kind": "baseline", "snapshot": sid, "file": o["file"],
                                    "prefix_len": o["prefix_len"], "statement": st}) + "\n")
    sample = random.Random(T7_SEED).sample(sorted(o["id"] for o in ws), T7_N)
    by = stream.by_id()
    with open(jobs / "t7.jsonl", "w") as f:
        for i in sample:
            o = by[i]
            f.write(json.dumps({"job": "t7:" + i, "kind": "t7", "snapshot": o["snapshot_id"], "file": o["file"],
                                "prefix_len": o["prefix_len"], "decl_end": o["decl_end"], "statement": o["statement"],
                                "proof": o["proof"]}) + "\n")
        # negative canary per snapshot: a sampled statement with a proof that cannot compile (unknown identifier)
        for sid in stream.snapshots:
            o = by[min(i for i in sample if by[i]["snapshot_id"] == sid)] if any(
                by[i]["snapshot_id"] == sid for i in sample) else min(
                (x for x in ws if x["snapshot_id"] == sid), key=lambda x: x["id"])
            f.write(json.dumps({"job": f"t7canary_bad:{sid}", "kind": "t7", "snapshot": sid, "file": o["file"],
                                "prefix_len": o["prefix_len"], "statement": o["statement"],
                                "proof": ":= by\n  exact nsdt_c1_no_such_lemma"}) + "\n")
    (cd / "t7_sample.json").write_text(json.dumps({"seed": T7_SEED, "n": T7_N, "population": "wake+test obligations",
                                                   "population_size": len(ws), "ids": sample}, indent=1))
    print(json.dumps({"stream": info, "by_split": summ["by_split"], "stages": [s["snapshot"] for s in stages]}))


def cmd_prejobs(a):
    """Baseline jobs for window-1 snapshots before the whole stream exists (window 1's new theorems are all its
    theorems, so its membership does not depend on window 2). Same job ids as cmd_stream; the checker is resumable
    per job id, so the full job file later only adds what is missing."""
    tasks = load_tasks()
    wins = windows_c1prep()
    jobs = C1 / "jobs"
    jobs.mkdir(exist_ok=True)
    n = 0
    with open(jobs / "baseline_pre.jsonl", "w") as f:
        for sid in a.snapshots.split(","):
            repo, w = sid.split("@")
            assert w == "w1"
            commit = wins[repo]["windows"][0]["end_commit"]
            bn = {t["thm_name"] for t in tasks if t["lean_root"] == repo}
            ths, _ = snapshot_theorems(C1 / "snap" / sid, C1 / "out" / sid)
            for t in ths:
                if t["decl"] in bn:
                    continue
                f.write(json.dumps({"job": f"b:{repo}@{commit}:{t['decl']}", "kind": "baseline", "snapshot": sid,
                                    "file": t["file"], "prefix_len": t["prefix_len"],
                                    "statement": t["statement"]}) + "\n")
                n += 1
    print("prejobs", n)


def load_stream():
    with open(C1 / "stream" / "stream.pkl", "rb") as f:
        return pickle.load(f)


# ----------------------------------------------------------------------------- guard
def cmd_guard(a):
    cd = Path(a.commit_dir)
    s = load_stream()
    guard = LeanHoldoutGuard(s.obligations, dev_projects=REPOS)
    lines, guard = run_t3(s, guard, seed=0)
    summ = t3_summary(lines)
    raised_controls = [{"kind": l["leak"], "rule": l["rule"], "detail": (l.get("detail") or "")[:160]}
                       for l in lines if l["part"] == "control" and l["raised"]]
    # which wake obligations those are (run_t3 does not keep the example's source id): recheck each wake obligation's
    # examples (wake, premise, repair as in c1prep.control_examples)
    raised_wake = []
    for o in s.obligations:
        if o["split"] != "wake":
            continue
        src = {"source_ids": [o["id"]]}
        exs = [dict(src, kind="wake", statement=o["statement"], input=o["src_up_to_decl"] + "\n" + o["statement"],
                    target=o["proof"])]
        exs += [dict(src, kind="premise", statement=o["statement"], input="goal: ...", target=d)
                for d in o["deps_project"][:3]]
        exs += [dict(src, kind="repair", statement=o["statement"], input="attempt:\nby rfl\nerror: unsolved goals",
                     target=o["proof"])]
        for ex in exs:
            try:
                guard.check(ex)
            except LeakError as err:
                raised_wake.append({"id": o["id"], "kind": ex["kind"], "rule": err.rule, "detail": str(err.detail)[:200]})
                break
    # proof-state examples of wake obligations (NEXTSTATE task), from the toolkit's training_data
    ns = {"n": 0, "raised": 0, "raised_items": []}
    for o in s.obligations:
        if o["split"] != "wake":
            continue
        for st in o.get("proof_states", []):
            ns["n"] += 1
            try:
                guard.check({"kind": "nextstate", "statement": o["statement"], "input": st, "target": "",
                             "source": "human", "source_ids": [o["id"]]})
            except LeakError as e:
                ns["raised"] += 1
                ns["raised_items"].append({"id": o["id"], "rule": e.rule, "detail": str(e.detail)[:160]})
    # L2 on the real edges
    kept = guard.filter_edges(s.edges)
    kept_ids = {id(e) for e in kept}
    held = {(o["repo"], o["decl"]) for o in s.obligations if o["split"] in LEAN_HELD_OUT}
    removed = [e for e in s.edges if id(e) not in kept_ids]
    exp = [e for e in s.edges if e["type"] == "proof_uses" and (e["snapshot_id"].split("@")[0], e["src"]) in held]
    l2 = {"edges": len(s.edges), "proof_uses": sum(1 for e in s.edges if e["type"] == "proof_uses"),
          "statement_uses": sum(1 for e in s.edges if e["type"] == "statement_uses"), "removed": len(removed),
          "expected_removed": len(exp), "removed_exactly_held_out_proof_uses": {id(e) for e in removed} ==
          {id(e) for e in exp},
          "held_out_statement_uses_kept": sum(1 for e in kept if e["type"] == "statement_uses" and
                                              (e["snapshot_id"].split("@")[0], e["src"]) in held)}
    # benchmark checks (U2, ISSUES 60)
    tasks = [t for t in load_tasks() if t["lean_root"] in REPOS]
    carry = [t["id"] for t in tasks if (t.get("ground_truth_proof") or "").strip() and
             t["ground_truth_proof"].strip()[:60] in t["thm_stmt"]]
    all_carry = [t["id"] for t in load_tasks() if (t.get("ground_truth_proof") or "").strip() and
                 t["ground_truth_proof"].strip()[:60] in t["thm_stmt"]]
    bench = [o for o in s.obligations if o["split"] == "benchmark"]
    stmt_leaks = [o["id"] for o in bench if (o.get("proof") or "").strip()[:60] and
                  o["proof"].strip()[:60] in o["statement"]]
    wake = [o for o in s.obligations if o["split"] == "wake"]
    gt = [(t["id"], " ".join(t["ground_truth_proof"].split())) for t in tasks
          if len(" ".join((t.get("ground_truth_proof") or "").split())) >= 40]
    wake_hits = []
    for o in wake:
        blob = " ".join((o["statement"] + " " + o["proof"] + " " + o["src_up_to_decl"]).split())
        for tid, g in gt:
            if g in blob:
                wake_hits.append({"id": o["id"], "task": tid})
    wake_bench_names = [o["id"] for o in wake if o["decl"] in {t["thm_name"] for t in tasks}]
    drop = sorted({r["id"] for r in raised_wake} | {r["id"] for r in ns["raised_items"]})
    (C1 / "stream" / "guard_drop.json").write_text(json.dumps({"drop_wake": drop, "raised_wake": raised_wake,
                                                               "raised_nextstate": ns["raised_items"]}, indent=1))
    out = {"t3_on_real_stream": summ, "controls_raised": raised_controls[:200], "raised_wake_obligations": raised_wake,
           "drop_wake_for_next_stream": drop, "stream_config": s.config,
           "n_controls_raised": len(raised_controls), "nextstate": ns, "L2": l2,
           "n_distinctive_held_out_proofs": guard.n_distinctive_proofs, "n_held_out_states": guard.n_states,
           "benchmark": {"tasks_in_dev_repos": len(tasks), "thm_stmt_carries_proof_all_500": len(all_carry),
                         "thm_stmt_carries_proof_dev_repos": len(carry),
                         "benchmark_statements_with_proof_after_cut": len(stmt_leaks),
                         "wake_obligations_containing_a_benchmark_proof": wake_hits,
                         "wake_obligations_with_benchmark_name": wake_bench_names}}
    (cd / "guard_summary.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ("n_controls_raised", "L2", "benchmark")})[:3000])
    print(json.dumps(summ)[:2000])


# ----------------------------------------------------------------------------- data card
def cmd_card(a):
    cd = Path(a.commit_dir)
    s = load_stream()
    rows_b, canaries = {}, []
    bpath = C1 / "check" / "baseline" / "rows.jsonl"
    if bpath.exists():
        for ln in bpath.read_text().splitlines():
            if ln.strip():
                r = json.loads(ln)
                if r["job"].startswith("b:"):
                    rows_b[r["job"][2:]] = r
                else:
                    canaries.append(r)
    builds = {}
    for r in csv.DictReader(open(C1 / "build_times.csv")):
        builds.setdefault(r["snapshot"], []).append(r)
    tk = list(csv.DictReader(open(C1 / "toolkit_builds.csv")))
    card = []
    for repo in REPOS:
        for w in (1, 2):
            sid = f"{repo}@w{w}"
            obs = [o for o in s.obligations if o["snapshot_id"] == sid and o["split"] in ("wake", "test")]
            bench = [o for o in s.obligations if o["snapshot_id"] == sid and o["split"] == "benchmark"]
            win = next(x for x in next(r for r in s.windows if r["repo"] == repo)["windows"] if x["window"] == w)
            consts, _ = snapshot_constants(C1 / "out" / sid)
            esum = json.loads((C1 / "out" / sid / "extract_summary.json").read_text())
            toks = [len(lean_proof_tokens(o["proof"])) for o in obs]
            lines = [len([l for l in o["proof"].splitlines() if l.strip()]) for o in obs]
            depth = [o.get("dep_depth", 0) for o in obs]
            trans = [o["n_deps_transitive"] for o in obs]
            rows_o = [rows_b[o["id"]] for o in obs if o["id"] in rows_b]
            checked = [r for r in rows_o if r["result"] in ("closed", "open", "budget")]
            closed = [r for r in checked if r["result"] == "closed"]
            by_tac = {}
            for r in closed:
                by_tac[r["closed_by"]] = by_tac.get(r["closed_by"], 0) + 1
            unavail = sorted({t for r in checked for t in r.get("unavailable", [])})
            mt = esum.get("mode_times") or {}
            ext_seconds = sum(v for v in mt.values())
            b_rows = builds.get(sid, [])
            card.append({
                "repo": repo, "window": w, "snapshot": sid, "commit": win["end_commit"], "end_date": win["end_date"],
                "toolchain": (C1 / "snap" / sid / "lean-toolchain").read_text().strip(),
                "build_s": sum(int(r["seconds"]) for r in b_rows),
                "build_attempts": [f"{r['attempt_kind']}:{r['seconds']}s:exit{r['exit']}" for r in b_rows],
                "build_all_s": esum["build_all"]["seconds"] + esum["build_all"].get("per_module_seconds", 0),
                "modules_built": esum["n_modules_built"], "source_files": esum["n_source_files"],
                "extraction_s": round(ext_seconds, 1), "extraction_s_by_mode": mt,
                "extractor": {m: (v["extractor"] + (":" + v["toolkit_commit"] if v.get("toolkit_commit") else ""))
                              for m, v in esum["modes"].items()},
                "fallback_modules_ok": f"{esum['fallback']['ok']}/{esum['fallback']['modules']}",
                "theorems_in_snapshot": win["n_theorems_snapshot"], "new": win["n_new"],
                "benchmark_named_held_out": win["n_benchmark"], "unproved_excluded": win.get("n_unproved_excluded", 0),
                "wake": sum(1 for o in obs if o["split"] == "wake"),
                "test": sum(1 for o in obs if o["split"] == "test"), "benchmark_tasks": len(bench),
                "materializer": {m: sum(1 for o in obs if o.get("materializer") == m) for m in ("ntp-toolkit", "fallback")},
                "proof_tokens": dist(toks), "proof_lines": dist(lines), "dep_depth": dist(depth),
                "deps_transitive": dist(trans),
                "baseline_checked": len(checked), "baseline_closed": len(closed),
                "baseline_share": round(len(closed) / len(checked), 4) if checked else None,
                "baseline_by_tactic": by_tac, "baseline_budget_exhausted": sum(1 for r in checked if r["result"] == "budget"),
                "baseline_prefix_error": sum(1 for r in checked if r.get("prefix_error")),
                "baseline_in_mutual": sum(1 for r in rows_o if r["result"] == "in_mutual"),
                "baseline_prefix_timeout": sum(1 for r in rows_o if r["result"] == "prefix_timeout"),
                "tactics_unavailable": unavail,
                "channel_c": definition_stats(consts),
            })
    can = {r["job"]: {"result": r["result"], "closed_by": r.get("closed_by"), "prefix_error": r.get("prefix_error")}
           for r in canaries}
    can_ok = all((v["result"] == "closed" and v["closed_by"] == "rfl") if k.startswith("canary_true")
                 else v["result"] != "closed" for k, v in can.items()) and len(can) == 16
    missing = sum(1 for o in s.obligations if o["split"] in ("wake", "test") and o["id"] not in rows_b)
    (cd / "baseline_canaries.json").write_text(json.dumps({"canaries": can, "all_as_expected": can_ok,
                                                           "obligations_without_row": missing}, indent=1))
    if missing or not can_ok:
        print("STRUCTURAL CHECK FAILED: canaries", can_ok, "missing rows", missing)
    (cd / "data_card.json").write_text(json.dumps(card, indent=1))
    flat = ["repo", "window", "commit", "toolchain", "build_s", "build_all_s", "extraction_s", "modules_built",
            "source_files", "theorems_in_snapshot", "new", "benchmark_named_held_out", "unproved_excluded", "wake", "test",
            "benchmark_tasks", "proof_tokens_median", "proof_tokens_p90", "proof_lines_median", "dep_depth_median",
            "dep_depth_p90", "dep_depth_max", "deps_transitive_median", "baseline_checked", "baseline_closed",
            "baseline_share", "defs", "defs_has_code", "defs_executable", "frac_executable"]
    with open(cd / "data_card.csv", "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(flat)
        for c in card:
            wr.writerow([c["repo"], c["window"], c["commit"][:10], c["toolchain"].split(":")[-1], c["build_s"],
                         c["build_all_s"], c["extraction_s"], c["modules_built"], c["source_files"],
                         c["theorems_in_snapshot"], c["new"], c["benchmark_named_held_out"], c["unproved_excluded"],
                         c["wake"], c["test"],
                         c["benchmark_tasks"], c["proof_tokens"].get("median"), c["proof_tokens"].get("p90"),
                         c["proof_lines"].get("median"), c["dep_depth"].get("median"), c["dep_depth"].get("p90"),
                         c["dep_depth"].get("max"), c["deps_transitive"].get("median"), c["baseline_checked"],
                         c["baseline_closed"], c["baseline_share"], c["channel_c"]["n_defs"],
                         c["channel_c"]["has_code"], c["channel_c"]["executable"], c["channel_c"]["frac_executable"]])
    (cd / "data_card.md").write_text(render_card(card))
    print(json.dumps(card, indent=1)[:6000])


def render_card(card):
    """The data card as Markdown (generated from data_card.json; method notes are in reports/C1.md)."""
    L = ["# C1 data card (generated by python -m nsdt_fv.eval.c1 card)", "",
         "One row per repository and window (snapshot = the window's last commit). Counts are of theorems; 'new' follows",
         "5.2 (absent from the previous window's snapshot by name and normalised statement). Proof length, dependency depth",
         "and the baseline share are over the window's wake+test obligations; benchmark tasks are listed separately.", "",
         "## Counts and extraction", "",
         "| snapshot | toolchain | build s | extra modules s | extraction s | modules built / files | theorems | new | benchmark-named held out | sorry/admit proofs (excluded) | wake | test | benchmark tasks |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in card:
        L.append(f"| {c['snapshot']} | {c['toolchain'].split(':')[-1]} | {c['build_s']} | {c['build_all_s']} | "
                 f"{c['extraction_s']} | {c['modules_built']} / {c['source_files']} | {c['theorems_in_snapshot']} | "
                 f"{c['new']} | {c['benchmark_named_held_out']} | {c['unproved_excluded']} | {c['wake']} | {c['test']} | "
                 f"{c['benchmark_tasks']} |")
    L += ["", "## Extractor per mode (toolkit:<ntp-toolkit commit> or fallback)", "",
          "| snapshot | full_proof_training_data | training_data | premises | declarations | imports | obligations from toolkit / fallback |",
          "|---|---|---|---|---|---|---|"]
    for c in card:
        e = c["extractor"]
        L.append(f"| {c['snapshot']} | {e.get('full_proof_training_data')} | {e.get('training_data')} | "
                 f"{e.get('premises')} | {e.get('declarations')} | {e.get('imports')} | "
                 f"{c['materializer']['ntp-toolkit']} / {c['materializer']['fallback']} |")
    L += ["", "## Proofs, dependencies, baseline tactic list, channel C", "",
          "| snapshot | proof tokens median / p90 | proof lines median / p90 | dependency depth median / p90 / max | transitive project deps median / p90 | baseline closed / checked (share) | closed by | not checkable (mutual) | definitions | with code | executable by channel C (share) | executable, with arguments |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in card:
        cc = c["channel_c"]
        bt = ", ".join(f"{k} {v}" for k, v in sorted(c["baseline_by_tactic"].items(), key=lambda kv: -kv[1]))
        L.append(f"| {c['snapshot']} | {c['proof_tokens'].get('median')} / {c['proof_tokens'].get('p90')} | "
                 f"{c['proof_lines'].get('median')} / {c['proof_lines'].get('p90')} | "
                 f"{c['dep_depth'].get('median')} / {c['dep_depth'].get('p90')} / {c['dep_depth'].get('max')} | "
                 f"{c['deps_transitive'].get('median')} / {c['deps_transitive'].get('p90')} | "
                 f"{c['baseline_closed']} / {c['baseline_checked']} ({c['baseline_share']}) | {bt} | "
                 f"{c['baseline_in_mutual']} | {cc['n_defs']} | {cc['has_code']} | {cc['executable']} "
                 f"({cc['frac_executable']}) | {cc['executable_with_args']} |")
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- T7
def cmd_t7(a):
    cd = Path(a.commit_dir)
    rows = [json.loads(x) for x in (C1 / "check" / "t7" / "rows.jsonl").read_text().splitlines() if x.strip()]
    summ = json.loads((C1 / "check" / "t7" / "summary.json").read_text())
    s = load_stream()
    by = s.by_id()
    out, can = [], {}
    for r in rows:
        if r["job"].startswith("t7canary_bad:"):
            can[r["job"]] = {"result": r["result"], "error": (r.get("error") or "")[:160]}
            continue
        o = by[r["job"][3:]]
        out.append({"id": o["id"], "snapshot": o["snapshot_id"], "split": o["split"], "materializer": o.get("materializer"),
                    "result": r["result"], "sorry": r.get("sorry"), "mode": r.get("mode"),
                    "prefix_error": r.get("prefix_error"), "error": r.get("error"), "check_s": r.get("check_s")})
    res = {}
    for r in out:
        res[r["result"]] = res.get(r["result"], 0) + 1
    (cd / "t7_results.json").write_text(json.dumps({"canaries_bad_proof": can,
                                                    "canaries_all_fail": all(v["result"] != "pass" for v in can.values())
                                                    and len(can) == 8,
                                                    "summary": {"n": len(out), "results": res,
                                                                "with_sorry_warning": sum(1 for r in out if r["sorry"]),
                                                                "checker": summ},
                                                    "rows": sorted(out, key=lambda r: r["id"])}, indent=1))
    print(json.dumps(res), [r for r in out if r["result"] != "pass"][:20])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["stream", "guard", "card", "t7", "prejobs"])
    ap.add_argument("--snapshots", default="")
    ap.add_argument("--fresh", action="store_true", help="stream: ignore a previous guard_drop.json")
    ap.add_argument("--commit-dir", default=str(C1 / "commit"))
    a = ap.parse_args(argv)
    {"stream": cmd_stream, "guard": cmd_guard, "card": cmd_card, "t7": cmd_t7, "prejobs": cmd_prejobs}[a.cmd](a)


if __name__ == "__main__":
    main()

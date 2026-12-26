"""N4A A1: one table of all candidates looked at, with the reason for each rejection, merging the source-level table
(runs/N4A/source_table.json), the decisions (n4a/decisions.json), the pod results (runs/N4A/pod/out/<name>/result.json,
build_times.csv) and the picks (runs/N4A/picks.json). Writes runs/N4A/candidates.json and candidates.md.

Viable (order, Acceptance 2): at least one window of 300 obligations, built within 2 hours (measured), one extractor
works (tried: the fallback extractor's output for the module is complete and lists its theorems, or ntp-toolkit's
full_proof_training_data produced lines), the license allows our use (an OSI license: Apache-2.0, MIT, BSD, LGPL, GPL).
'windows of 300 obligations' = name-level windows of >= 300 new names times the measured extraction yield
(fallback non-auxiliary theorems of the module / source-level theorems of the module file, capped at 1).
python -m nsdt_fv.n4a.candidates_table
"""
import csv
import json
import os

from nsdt_fv.n4a import scan

OUT = os.path.join(scan.PKG, "runs", "N4A")
HERE = os.path.dirname(os.path.abspath(__file__))
# coarse area groups used to count 'different areas' (the order's list: program verification, compilers, cryptography,
# distributed systems, hardware, algorithms, logic, pure mathematics; plus physics)
AREA_GROUP = {"cedar-spec": "program verification", "aeneas": "program verification", "LNSym": "hardware",
              "LeanHardware": "hardware", "riscv-lean": "hardware", "z-lean": "cryptography", "SampCert": "probabilistic programs (privacy)",
              "Foundation": "logic", "con-nf": "logic", "lean4lean": "logic", "cslib": "algorithms/CS theory",
              "lean-regex": "algorithms/CS theory", "raft-lean-squad": "distributed systems", "EquiVM": "smart contracts",
              "PhysLean": "physics", "FLT": "pure mathematics", "carleson": "pure mathematics"}
OK_LICENSES = {"Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause", "LGPL-2.1", "GPL-3.0"}


def main():
    src = {r["name"]: r for r in json.load(open(os.path.join(OUT, "source_table.json")))}
    dec = json.load(open(os.path.join(HERE, "decisions.json")))
    picks = json.load(open(os.path.join(OUT, "picks.json")))
    pod = {}
    pd = os.path.join(OUT, "pod", "out")
    if os.path.isdir(pd):
        for n in os.listdir(pd):
            p = os.path.join(pd, n, "result.json")
            if os.path.exists(p):
                pod[n] = json.load(open(p))
                for k in ("build", "extract"):        # the step files are the final ones (extract.json is recounted)
                    q = os.path.join(pd, n, k + ".json")
                    if os.path.exists(q):
                        pod[n][k] = json.load(open(q))
    times = {}
    bt = os.path.join(OUT, "pod", "build_times.csv")
    if os.path.exists(bt):
        for r in csv.DictReader(open(bt)):
            times.setdefault(r["name"], {})[r["step"]] = (int(r["seconds"]), r["exit"])
    rows = []
    for c in scan.load_candidates():
        n = c["name"]
        s = src.get(n, {})
        status, why = dec.get(n, ["?", ""])
        r = {"name": n, "url": c["url"], "area": c["area"], "area_group": AREA_GROUP.get(n, ""), "license": s.get("license"), "commits": s.get("commits"),
             "dates": f"{s.get('first')}..{s.get('head_date')}" if s else None, "live_names": s.get("live_names"),
             "name_windows_ge300": s.get("name_windows_ge300"), "post_qwen3_names": s.get("post_qwen3_share_names"),
             "toolchain": "; ".join(sorted({v.split(":")[-1] for p, v in s.get("toolchains", []) if not v.endswith("lean-toolchain")})) if s else None,
             "overlap_keys": sum(s.get("vsb_key_overlap", {}).values()) if s else None, "deps_on_23": s.get("vsb_deps"),
             "decision": status, "reason": why}
        if n in pod:
            b, e = pod[n].get("build", {}), pod[n].get("extract", {})
            src_cnt = picks.get(n, [None, None, None])[2]
            fb_ok = bool(e.get("fallback_complete")) and e.get("fallback_theorems_in_module", 0) > 0
            yld = min(1.0, e.get("fallback_theorems_in_module", 0) / src_cnt) if (src_cnt and fb_ok) else None
            built = b.get("rc_build") == 0 and not b.get("timed_out") and b.get("total_s", 1e9) <= 7200
            wins300 = None
            if yld is not None and s:
                wins300 = sum(1 for w in s["name_windows"] if w["n_new"] * yld >= 300)
            lic_ok = r["license"] in OK_LICENSES
            viable = bool(built and (fb_ok or e.get("toolkit_ok")) and lic_ok and wins300)
            r.update(build_commit=pod[n]["commit"][:12], build_toolchain=b.get("toolchain"), build_total_s=b.get("total_s"),
                     build_rc=b.get("rc_build"), cache_s=times.get(n, {}).get("cache", (None,))[0],
                     module=e.get("module"), module_src_theorems=src_cnt,
                     fallback_ok=fb_ok, fallback_theorems=e.get("fallback_theorems_in_module"), toolkit_ok=e.get("toolkit_ok"),
                     toolkit_tried=e.get("toolkit_tried"), yield_=yld, windows_ge300_obligations=wins300,
                     est_obligations_live=round(s["live_names"] * yld) if (yld and s) else None, viable=viable)
            if not viable:
                bits = []
                if not built:
                    bits.append("build failed or over 2 h" if b else "not built")
                if not (fb_ok or e.get("toolkit_ok")):
                    bits.append("no extractor worked")
                if not lic_ok:
                    bits.append(f"license {r['license']}")
                if built and (fb_ok or e.get("toolkit_ok")) and not wins300:
                    bits.append("no window of >= 300 obligations after the yield")
                r["decision"], r["reason"] = "rejected (pod)", "; ".join(bits)
            else:
                r["decision"] = "viable"
        rows.append(r)
    json.dump(rows, open(os.path.join(OUT, "candidates.json"), "w"), indent=1)
    via = [r for r in rows if r["decision"] == "viable"]
    L = ["# N4A candidates (generated by nsdt_fv.n4a.candidates_table)", "",
         f"**{len(via)} viable repositories in {len({r['area_group'] for r in via})} different areas** "
         f"({', '.join(sorted({r['area_group'] for r in via}))}) out of {len(rows)} candidates "
         "looked at (viable = a window of >= 300 obligations, built within 2 h on the pod (measured), one extractor works "
         "(tried on the pod), license allows our use). Build = measured on the pod (12 CPUs, 64 GB), at the HEAD commit "
         "of the scan, cache + build. Obligations = name-level counts x the measured extraction yield.", "",
         "| repo | area (group) | license | decision | reason | history: commits, first..last | live names (est. obligations) | windows >=300 obligations | "
         "post-Qwen3 | toolchain | build (s, measured) | extractor (fallback / toolkit) |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    order = {"viable": 0, "rejected (pod)": 1, "pod": 1, "second-wave": 2, "rejected": 3}
    for r in sorted(rows, key=lambda r: (order.get(r["decision"], 4), r["name"].lower())):
        ext = ""
        if "fallback_ok" in r:
            ext = (f"fallback {'ok' if r['fallback_ok'] else 'failed'} ({r['fallback_theorems']}/{r['module_src_theorems']} "
                   f"theorems of {r['module']}) / toolkit {'ok' if r['toolkit_ok'] else 'failed'}")
        est = f"{r['live_names']}" + (f" ({r['est_obligations_live']})" if r.get("est_obligations_live") else "")
        bs = f"{r['build_total_s']}" + (f" (cache {r['cache_s']})" if r.get("cache_s") else "") if "build_total_s" in r else "not built"
        w = r.get("windows_ge300_obligations", r.get("name_windows_ge300"))
        L.append(f"| {r['name']} | {r['area']}{' (' + r['area_group'] + ')' if r['area_group'] else ''} | {r['license']} | {r['decision']} | {r['reason']} | {r['commits']}, {r['dates']} | {est} | {w} | "
                 f"{r['post_qwen3_names']} | {r['toolchain']} | {bs} | {ext} |")
    open(os.path.join(OUT, "candidates.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L[:3]))


if __name__ == "__main__":
    main()

"""C1: the extraction-based stream builder (data/extract.py) on synthetic snapshots; no Lean needed."""
from nsdt_fv.data.extract import (build_extracted_stream, depth_and_closure, find_body_start, redact_prefix,
                                  redact_text, statement_key, dependency_graph, definition_stats)
from nsdt_fv.data.holdout import LeakError, LeanHoldoutGuard


def test_find_body_start():
    t = "theorem foo (x : Nat) (h : x = (by exact 1)) : x = x := by rfl"
    assert t[find_body_start(t, 8):].startswith(":= by rfl")
    t2 = "theorem bar : ∀ n : Nat, n = n\n  | 0 => rfl\n  | n+1 => rfl"
    assert t2[find_body_start(t2, 8):].startswith("| 0")
    t3 = "theorem baz -- a := comment\n  : True := trivial"
    assert t3[find_body_start(t3, 8):] == ":= trivial"
    t4 = 'theorem q : "a:=b" = "a:=b" := rfl'
    assert t4[find_body_start(t4, 8):] == ":= rfl"
    assert find_body_start("theorem r", 8) is None


def test_statement_key_normalises():
    assert statement_key("/-- doc -/\n@[simp] lemma foo : 1 = 1") == statement_key("theorem  foo :\n  1 = 1")
    assert statement_key("theorem foo : 1 = 1") != statement_key("theorem foo : 2 = 2")
    assert statement_key("private theorem foo : 1 = 1") == statement_key("theorem foo : 1 = 1")


def test_sorry_proofs_are_not_obligations():
    snaps, hists, tasks, ft = _synthetic()
    snaps["R@w1"]["theorems"][0] = dict(snaps["R@w1"]["theorems"][0], proof=":= by\n  sorry", has_sorry=True)
    s, _ = build_extracted_stream(["R"], snaps, hists, tasks, ft)
    w1 = s.windows[0]["windows"][0]
    assert w1["n_unproved_excluded"] == 1 and w1["n_wake"] + w1["n_test"] == 4
    assert not any(o["decl"] == "R.t1" and o["window"] == 1 for o in s.obligations)


def test_statement_key_ignores_reformatting():
    assert statement_key("theorem f {n: ℕ} (v : Vector α n) : v = v") == \
        statement_key("theorem f {n : ℕ}\n  (v : Vector α n) :\n    v = v")


def test_redact_text():
    pre = "theorem g : P := by simp only [foo]; rfl\ntheorem h : Q := by exact bar\n"
    red, n = redact_text(pre, [("g", ":= by simp only [foo]; rfl"), ("zz", ":= by exact bar")])
    assert n == 1 and "simp only [foo]" not in red and "exact bar" in red    # 'zz' does not occur: not touched


def test_redact_prefix():
    text = "theorem a : P := by\n  secret_a\ntheorem b : Q := by\n  open_b\ntheorem c : R := by simp\n"
    sa = 0
    ea = text.index("theorem b")
    plen = text.index("theorem c")
    red = redact_prefix(text, plen, [(sa, ea - 1, ":= by\n  secret_a")])
    assert "secret_a" not in red and "open_b" in red and ":= by sorry" in red
    assert red.endswith(text[ea:plen])


def test_depth_and_closure_with_cycle():
    g = {"a": {"b"}, "b": {"c"}, "c": set(), "m1": {"m2"}, "m2": {"m1", "c"}}
    d, n = depth_and_closure(g)
    assert d["c"] == 0 and d["b"] == 1 and d["a"] == 2
    assert n["a"] == 2 and n["c"] == 0
    assert d["m1"] >= 1 and d["m2"] >= 1


def _const(name, kind="theorem", deps=(), module="M", line=1, **kw):
    return dict({"rec": "const", "name": name, "kind": kind, "module": module, "aux": False,
                 "range": {"line": line, "col": 0, "endLine": line, "endCol": 10, "selLine": line, "selCol": 8},
                 "deps_value": list(deps), "deps_type": []}, **kw)


def test_dependency_graph_and_defs():
    cs = [_const("A.f", "def", has_code=True, data_sig=True, has_explicit_args=True),
          _const("A.g", "def", has_code=False, noncomputable=True), _const("A.i", "def", instance=True),
          _const("A.t", deps=["A.f", "A.f.eq_1", "Nat.add"])]
    g = dependency_graph(cs)
    assert g["A.t"] == {"A.f"}
    s = definition_stats(cs)
    assert s["n_defs"] == 2 and s["has_code"] == 1 and s["executable"] == 1


def _th(name, stmt, proof, file="F.lean", start=0):
    return {"decl": name, "module": "F", "file": file, "prefix_len": start, "decl_start": start,
            "decl_end": start + len(stmt) + len(proof) + 1, "statement": stmt, "proof": proof,
            "materializer": "ntp-toolkit", "deps_value": [], "deps_type": [], "n_deps_library": 0, "depth": 0,
            "n_deps_transitive": 0, "proof_states": [], "key": [name, statement_key(stmt)]}


def _synthetic():
    # repo R: w1 has t1..t5 and the benchmark-named B; w2 adds t6..t10, changes t5's statement, keeps the rest
    def texts(n, changed=False):
        k = n.split(".")[-1]
        stmt = f"theorem {n} : v_{k} = v_{k}" if not changed else f"theorem {n} : w_{k} = w_{k}"
        proof = f":= by\n  tac_{k} lemma_{k} arg_{k} more_{k} words_{k} here_{k} and_{k} then_{k} done_{k} end_{k}"
        if changed:
            proof = proof.replace("tac_", "newtac_").replace("lemma_", "newlemma_")
        return stmt, proof
    names1 = [f"R.t{i}" for i in range(1, 6)]
    src1, ths1 = "", []
    for n in names1 + ["R.B"]:
        stmt, proof = texts(n)
        ths1.append(_th(n, stmt, proof, start=len(src1)))
        src1 += stmt + " " + proof + "\n"
    src2, ths2 = "", []
    names2 = names1[:4] + ["R.t5"] + [f"R.t{i}" for i in range(6, 11)] + ["R.B"]
    for n in names2:
        stmt, proof = texts(n, changed=(n == "R.t5"))
        ths2.append(_th(n, stmt, proof, start=len(src2)))
        src2 += stmt + " " + proof + "\n"
    commits = [[f"{k:040x}", f"2025-01-{k + 1:02d}T00:00:00Z", 1, 0, 0, 0, 0] for k in range(10)]
    hist = {"repo": "R", "commits": commits, "decls": [], "n_history_commits": 10, "n_forward_commits": 0}
    snaps = {"R@w1": {"repo": "R", "commit": commits[4][0], "window": 1, "end_date": commits[4][1], "end_index": 4,
                      "theorems": ths1},
             "R@w2": {"repo": "R", "commit": commits[9][0], "window": 2, "end_date": commits[9][1], "end_index": 9,
                      "theorems": ths2}}
    tasks = [{"id": 7, "lean_root": "R", "thm_name": "R.B", "thm_stmt": "theorem R.B : v_B = v_B := by\n  tac_B lemma_B",
              "ground_truth_proof": ":= by\n  tac_B lemma_B", "rel_path": "F.lean", "local_ctx": "",
              "imports": []}]
    texts = {"R@w1": src1, "R@w2": src2}
    return snaps, {"R": hist}, tasks, (lambda sid, rel: texts[sid])


def test_build_extracted_stream_membership_and_holdout():
    snaps, hists, tasks, ft = _synthetic()
    s, det = build_extracted_stream(["R"], snaps, hists, tasks, ft)
    w = {x["window"]: x for x in s.windows[0]["windows"]}
    assert w[1]["n_new"] == 6 and w[1]["n_benchmark"] == 1 and w[1]["n_wake"] + w[1]["n_test"] == 5
    assert w[2]["n_new"] == 6 and w[2]["n_benchmark"] == 0      # t5 (new statement) + t6..t10
    assert [sid for sid, _ in s.stages] == ["R@w1", "R@w2"]
    assert det["R@w2"]["reentered_test_names"] == 1          # R.t5: test in w1, new again in w2 (statement changed)
    bench = [o for o in s.obligations if o["split"] == "benchmark"]
    assert len(bench) == 1 and "tac_B" not in bench[0]["statement"]      # ISSUES 60 cut
    assert not any(o["decl"] == "R.B" and o["split"] == "wake" for o in s.obligations)
    held = [o for o in s.obligations if o["split"] in ("test", "benchmark")]
    wake = [o for o in s.obligations if o["split"] == "wake"]
    for o in wake:     # held-out proofs are redacted from every wake prefix, in both windows
        for h in held:
            if h["proof"] and h["decl"] != o["decl"]:
                assert h["proof"] not in o["src_up_to_decl"]
    g = LeanHoldoutGuard(s.obligations, dev_projects=["R"])
    for o in wake:
        g.check({"kind": "wake", "statement": o["statement"], "input": o["src_up_to_decl"] + "\n" + o["statement"],
                 "target": o["proof"], "source_ids": [o["id"]]})
    t = next(o for o in s.obligations if o["split"] == "test")
    try:
        g.check({"kind": "wake", "statement": "theorem other : z = z", "input": "", "target": t["proof"]})
        raised = False
    except LeakError:
        raised = True
    assert raised


def test_unredacted_prefix_is_caught_by_guard():
    snaps, hists, tasks, ft = _synthetic()
    s, _ = build_extracted_stream(["R"], snaps, hists, tasks, ft)
    g = LeanHoldoutGuard(s.obligations, dev_projects=["R"])
    t = next(o for o in s.obligations if o["split"] == "test")
    w = next(o for o in s.obligations if o["split"] == "wake")
    try:
        g.check({"kind": "wake", "statement": w["statement"], "input": "prefix\n" + t["proof"] + "\n",
                 "target": w["proof"], "source_ids": [w["id"]]})
        raised = False
    except LeakError:
        raised = True
    assert raised

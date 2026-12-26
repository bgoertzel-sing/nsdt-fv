"""N4A (pod side): recount every fallback extraction output with the final rule and update its extract.json:
fallback_complete = the output ends with the extractor's end record; fallback_theorems_in_module = theorem records of the
module that are not auxiliary and have a source range; fallback_theorems_all = all theorem records. Prints one line per
candidate. Only counts leave the pod.   python3 ~/n4a/bin/pod_recount.py [~/n4a/out]
"""
import json
import os
import sys

out = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/n4a/out")
for n in sorted(os.listdir(out)):
    d = os.path.join(out, n)
    ep, fp = os.path.join(d, "extract.json"), os.path.join(d, "fallback.jsonl")
    if not os.path.exists(ep):
        continue
    e = json.load(open(ep))
    a = m = 0
    end = False
    if os.path.exists(fp):
        for line in open(fp, errors="replace"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("rec") == "end":
                end = True
            if r.get("rec") == "const" and r.get("kind") == "theorem":
                a += 1
                m += (not r.get("aux")) and bool(r.get("range")) and r.get("module") == e.get("module")
    e.update(fallback_complete=int(end), fallback_theorems_in_module=m, fallback_theorems_all=a, recounted=True)
    json.dump(e, open(ep, "w"))
    print(n, e["module"], "complete" if end else "INCOMPLETE", m, a)

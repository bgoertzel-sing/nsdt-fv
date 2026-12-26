"""N4A: choose the one module per candidate for the extraction try (pop-os side, reads the bare clone, runs nothing).
The module = the .lean file under the Lean project's directory, at the build commit, with the most theorem/lemma
declarations among files with at most MAX theorems (so that the try is quick), outside test-like paths. Prints
'<name> <subdir> <commit> <Module> <n_theorems>' (module name = path relative to the project dir, srcDir stripped when
the lakefile declares one). Usage: python -m nsdt_fv.n4a.pick_module --clones DIR name[:subdir] ...
"""
import argparse
import re
import subprocess

from nsdt_fv.bench import vsb_history as vh

MAX = 80


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clones", required=True)
    ap.add_argument("items", nargs="+")
    a = ap.parse_args()
    for it in a.items:
        name, _, sub = it.partition(":")
        sub = sub or "."
        g = vh.Git(f"{a.clones}/{name}.git")
        commit = g.run("rev-parse", "HEAD").strip()
        pre = "" if sub == "." else sub.rstrip("/") + "/"
        srcdirs = []
        for lf in ("lakefile.lean", "lakefile.toml"):
            r = subprocess.run(["git", "-C", g.dir, "show", f"{commit}:{pre}{lf}"], capture_output=True)
            if r.returncode == 0:
                srcdirs += re.findall(r'srcDir\s*:?=\s*"([^"]+)"', r.stdout.decode("utf-8", "replace"))
        best = None
        for path, sha in g.lean_tree(commit).items():
            if not path.startswith(pre) or vh.testlike(path) or "/lakefile" in "/" + path:
                continue
            n = len(g.decls(sha))
            if n > MAX or n == 0:
                continue
            if best is None or n > best[0]:
                best = (n, path)
        if best is None:
            print(name, sub, commit, "NONE", 0)
            continue
        rel = best[1][len(pre):-5]
        for sd in sorted(srcdirs, key=len, reverse=True):
            sd = sd.strip("./")
            if sd and rel.startswith(sd + "/"):
                rel = rel[len(sd) + 1:]
                break
        print(name, sub, commit, rel.replace("/", "."), best[0])


if __name__ == "__main__":
    main()

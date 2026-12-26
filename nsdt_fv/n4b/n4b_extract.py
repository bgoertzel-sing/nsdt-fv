#!/usr/bin/env python3
"""N4B extraction on the pod (order t-2026-12-26-nsdt-fv-n4b-pilot): the pilot stages' obligations at their window end
commits, in C1's field names, so that C2's prompt code (c2_lib) and N2's checker (n2_check.py) run on them unchanged.

  ~/c2/venv/bin/python n4b_extract.py [--no-lean]

Inputs: ~/n4b/members/<repo>.json (n4b_members.py: name hashes of the window's new names and their wake/test split,
from N4A's histories), the snapshots built by N4A at the window end commits (~/n4b/snap/<repo>@n4b -> ~/n4a/snap/<repo>).
Steps per repository:
  1. the source scanner that defined the windows (bench/vsb_history.scan_lean_spans) maps each member name hash to its
     file and qualified name at the end commit (a hash found in several files is dropped as ambiguous);
  2. C2's parser (c2_extract.parse_tree, the one C2's indexes use) gives the declaration's statement, proof and offsets
     (matched by file and qualified name);
  3. the plan's Appendix A fallback extractor (N4A's port, fallback_extract_n4a.lean) runs once per module holding a
     member (modules not built by the default target are built first with 'lake build <module>'), with every project
     module named, and gives the Lean facts: the constant is a theorem (kind thmInfo) and its project dependencies
     (statement and proof, auxiliary constants expanded), which C2's curated context uses (deps_project).
An obligation needs all three. Dropped members are listed with their reason in ~/n4b/stream/extract.json.
Writes ~/n4b/stream/obligations.jsonl (texts; stays on the pod) and extract.json (counts, reasons, hashes; no text).
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HOME = Path(os.path.expanduser('~'))
N4B = Path(os.environ.get('N4B', HOME / 'n4b'))
sys.path.insert(0, str(HOME / 'c3' / 'bin'))
sys.path.insert(0, str(N4B / 'code'))
import c2_extract as X  # noqa: E402
import c2_lib as L2  # noqa: E402
from nsdt_fv.bench import vsb_history as vh  # noqa: E402

PILOT = ('lean4lean', 'FLT')
ENV = dict(os.environ)
ENV['PATH'] = str(HOME / '.elan' / 'bin') + ':' + ENV.get('PATH', '')
for k in ('http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY'):
    ENV.pop(k, None)


def sha(s):
    return hashlib.sha256(s.encode('utf-8', 'surrogateescape')).hexdigest()


def git(S, *a):
    return subprocess.run(['git', '-C', str(S)] + list(a), capture_output=True, text=True).stdout.strip()


def fallback(S, mod, mods, out, log):
    if out.exists() and '"rec":"end"' in out.read_text()[-400:]:
        return 0
    with open(log, 'a') as lg:
        rc = subprocess.run(['lake', 'env', 'lean', '--run', str(N4B / 'bin' / 'fallback_extract_n4a.lean'), str(out), mod]
                            + [m for m in mods if m != mod], cwd=S, env=ENV, stdout=lg, stderr=lg, timeout=3600).returncode
    return rc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-lean', action='store_true', help='scanner and parser only (probe)')
    a = ap.parse_args()
    sd = N4B / 'stream'
    (sd / 'fallback').mkdir(parents=True, exist_ok=True)
    (N4B / 'logs').mkdir(exist_ok=True)
    t0 = time.time()
    obs, summ = [], {}
    for repo in PILOT:
        sid = f'{repo}@n4b'
        S = N4B / 'snap' / sid
        m = json.loads((N4B / 'members' / f'{repo}.json').read_text())
        head = git(S, 'rev-parse', 'HEAD')
        assert head == m['end_commit'], (repo, head, m['end_commit'])
        dirty = [l for l in git(S, 'status', '--porcelain', '--untracked-files=no').splitlines() if l.strip()]
        want = {x['name_sha16']: x for x in m['members']}
        drop = {}
        # 1. scanner
        hits = {}
        for p in sorted(S.rglob('*.lean')):
            rel = str(p.relative_to(S))
            if vh.VENDORED.search(rel + '/') or rel.startswith('.lake/'):
                continue
            try:
                _, spans = vh.scan_lean_spans(p.read_text(encoding='utf-8'))
            except Exception:
                continue
            for sp in spans:
                h = vh.h16(sp['qname'])
                if h in want:
                    hits.setdefault(h, set()).add((rel, sp['qname']))
        for h in want:
            if h not in hits:
                drop[h] = 'not found by the scanner at the end commit'
            elif len(hits[h]) > 1:
                drop[h] = 'ambiguous: name in several files'
        # 2. parser
        files, decls = X.parse_tree(S)
        by = {}
        for d in decls:
            if d.get('name'):
                by.setdefault((d['rel_path'], d['name']), []).append(d)
        cand = {}
        for h, hs in hits.items():
            if h in drop:
                continue
            rel, q = next(iter(hs))
            ds = by.get((rel, q), [])
            if len(ds) != 1:
                drop[h] = 'parser: no declaration' if not ds else 'parser: several declarations'
                continue
            d = ds[0]
            if d['kind'] != 'theorem':
                drop[h] = f"parser kind {d['kind']}"
                continue
            if not (d.get('ground_truth_proof') or '').strip():
                drop[h] = 'parser: empty proof'
                continue
            if L2.has_sorry(d['ground_truth_proof']):
                drop[h] = 'proof contains sorry'
                continue
            cand[h] = d
        # 3. Lean facts
        mod2src, unbuilt = L2.project_modules(S)
        src2mod = {v: k for k, v in mod2src.items()}
        src2mod.update({v: k for k, v in unbuilt.items()})
        allmods = sorted(set(mod2src) | set(unbuilt))
        need = sorted({src2mod.get(d['rel_path']) for d in cand.values()} - {None})
        for h, d in list(cand.items()):
            if d['rel_path'] not in src2mod:
                drop[h] = 'file is not a project module'
                cand.pop(h)
        lean = {}
        mstat = {}
        if not a.no_lean:
            for mod in need:
                out = sd / 'fallback' / f'{sid}.{mod}.jsonl'
                log = N4B / 'logs' / f'extract.{sid}.log'
                rc_b = 0
                if mod in unbuilt and mod not in mod2src:
                    with open(log, 'a') as lg:
                        rc_b = subprocess.run(['lake', 'build', mod], cwd=S, env=ENV, stdout=lg, stderr=lg,
                                              timeout=7200).returncode
                rc = fallback(S, mod, allmods, out, log) if rc_b == 0 else -1
                n = 0
                if out.exists():
                    for l in open(out):
                        r = json.loads(l)
                        if r.get('rec') == 'const' and not r.get('aux'):
                            lean[(r['module'], r['name'])] = r
                            n += 1
                mstat[mod] = {'rc_build': rc_b, 'rc_fallback': rc, 'consts': n}
            for h, d in list(cand.items()):
                mod = src2mod[d['rel_path']]
                r = lean.get((mod, d['name']))
                if r is None:
                    drop[h] = 'fallback extractor: no constant' if mstat[mod]['rc_fallback'] == 0 else \
                        f"fallback extractor failed on the module (build rc {mstat[mod]['rc_build']}, rc {mstat[mod]['rc_fallback']})"
                    cand.pop(h)
                    continue
                if r['kind'] != 'theorem':
                    drop[h] = f"Lean kind {r['kind']}"
                    cand.pop(h)
                    continue
        n_ok = Counter()
        for h, d in sorted(cand.items(), key=lambda kv: (kv[1]['rel_path'], kv[1]['start'])):
            mm = want[h]
            mod = src2mod[d['rel_path']]
            r = lean.get((mod, d['name']), {})
            text = (S / d['rel_path']).read_text(encoding='utf-8')
            deps = sorted((set(r.get('deps_type', [])) | set(r.get('deps_value', []))) - {d['name']})
            o = {'id': f"{sid}:{d['name']}", 'repo': repo, 'snapshot_id': sid, 'commit': head, 'split': mm['split'],
                 'file': d['rel_path'], 'module': mod, 'prefix_len': d['start'], 'decl_end': d['end'],
                 'src_up_to_decl': text[:d['start']], 'thm_name': d['name'], 'thm_stmt': d['thm_stmt'],
                 'ground_truth_proof': d['ground_truth_proof'], 'deps_project': deps,
                 'entry_commit': mm['entry_commit'], 'entry_date': mm['entry_date'], 'name_sha16': h}
            obs.append(o)
            n_ok[mm['split']] += 1
        summ[sid] = {'repo': repo, 'commit': head, 'worktree_modified_tracked_files': dirty, 'members': len(want),
                     'members_by_split': dict(Counter(x['split'] for x in want.values())),
                     'obligations_by_split': dict(n_ok), 'dropped': len(drop),
                     'dropped_by_split': dict(Counter(want[h]['split'] for h in drop)),
                     'drop_reasons': dict(Counter(drop.values())),
                     'dropped_members': [{'name_sha16': h, 'split': want[h]['split'], 'reason': w} for h, w in sorted(drop.items())],
                     'modules_used': mstat, 'n_project_modules': len(allmods)}
        print(sid, json.dumps({k: v for k, v in summ[sid].items() if k not in ('dropped_members', 'modules_used')}),
              f'{time.time() - t0:.0f}s', flush=True)
    if a.no_lean:
        return
    tmp = sd / 'obligations.jsonl.tmp'
    tmp.write_text(''.join(json.dumps(o, ensure_ascii=False) + '\n' for o in obs))
    os.replace(tmp, sd / 'obligations.jsonl')
    man = [{'id_sha': sha(o['id']), 'name_sha16': o['name_sha16'], 'snapshot': o['snapshot_id'], 'split': o['split'],
            'statement_sha256': sha(o['thm_stmt']), 'proof_sha256': sha(o['ground_truth_proof']),
            'prefix_sha256': sha(o['src_up_to_decl']), 'n_deps_project': len(o['deps_project'])} for o in obs]
    (sd / 'extract.json').write_text(json.dumps({'snapshots': summ, 'n_obligations': len(obs),
                                                  'obligations_sha256': sha((sd / 'obligations.jsonl').read_text()),
                                                  'manifest': man, 'seconds': round(time.time() - t0)}, indent=1))
    (N4B / 'done').mkdir(exist_ok=True)
    (N4B / 'done' / 'extract').write_text(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))


if __name__ == '__main__':
    main()


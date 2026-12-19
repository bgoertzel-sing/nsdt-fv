#!/usr/bin/env python3
"""Make every git dependency pinned in a Lake project's lake-manifest.json present at its pinned rev before
'lake exe cache get' / 'lake build' run (pod side). Two failures seen at C0 that this removes, without changing any
pinned rev: (1) a transient 'git exited with code 128' while Lake clones a dependency, (2) a pinned rev that is no
longer on any branch of its remote (lean-mlir's Cli d9fc8ae2), which Lake's branch fetch cannot find but GitHub
still serves by SHA ('git fetch origin <sha>'). Retries each git command up to 4 times.
Usage: prefetch_revs.py <project dir>"""
import json, os, subprocess, sys, time


def git(args, cwd=None):
    for a in range(4):
        r = subprocess.run(['git'] + args, cwd=cwd, capture_output=True, text=True)
        if r.returncode == 0:
            return True
        time.sleep(5 * (a + 1))
    print('git failed:', ' '.join(args), r.stderr.strip()[-300:], flush=True)
    return False


def has_rev(d, rev):
    return subprocess.run(['git', 'cat-file', '-e', rev + '^{commit}'], cwd=d, capture_output=True).returncode == 0


def main(proj):
    m = json.load(open(os.path.join(proj, 'lake-manifest.json')))
    pdir = os.path.join(proj, m.get('packagesDir', '.lake/packages'))
    os.makedirs(pdir, exist_ok=True)
    bad = 0
    for p in m.get('packages', []):
        if p.get('type') != 'git':
            continue
        d = os.path.join(pdir, p['name'])
        if not os.path.isdir(os.path.join(d, '.git')):
            if os.path.exists(d):
                subprocess.run(['rm', '-rf', d])
            if not git(['clone', '-q', p['url'], d]):
                bad += 1
                continue
        if not has_rev(d, p['rev']):
            git(['fetch', '-q', 'origin', p['rev']], cwd=d)
        ok = has_rev(d, p['rev']) and git(['checkout', '-q', p['rev']], cwd=d)
        print(p['name'], p['rev'][:8], 'ok' if ok else 'MISSING', flush=True)
        bad += 0 if ok else 1
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main(sys.argv[1])

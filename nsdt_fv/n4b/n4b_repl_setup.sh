#!/usr/bin/env bash
# N4B: leanprover-community/repl for the pilot snapshots' toolchains (pod side), as c1/c1_repl_setup.sh does it: the repl
# source (~/c0/repl/src) at the tag equal to the toolchain, built with that exact toolchain in its lean-toolchain. The
# checker (n2_check.py with C1=~/n4b) finds it at ~/n4b/repl/<version>. Done marker ~/n4b/done/repl.<version>.
# Usage: n4b_repl_setup.sh leanprover/lean4:v4.36.0 leanprover/lean4:v4.37.0-rc1
set -u
N4B=${N4B:-$HOME/n4b}; C0=${C0:-$HOME/c0}
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$N4B/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
mkdir -p "$N4B/repl" "$N4B/done" "$N4B/logs" "$N4B/tmp"
for tc in "$@"; do
  key=${tc##*:}
  [ -e "$N4B/done/repl.$key" ] && { echo "skip $key"; continue; }
  elan toolchain install "$tc" >/dev/null 2>&1 || true
  tag=$key
  git -C "$C0/repl/src" rev-parse -q --verify "refs/tags/$tag" >/dev/null || { echo "$key: no repl tag $tag"; continue; }
  d=$N4B/repl/$key
  rm -rf "$d"; git -C "$C0/repl/src" worktree prune
  git -C "$C0/repl/src" worktree add -q -f --detach "$d" "$tag" 2>/dev/null || { cp -r "$C0/repl/src" "$d" && git -C "$d" checkout -q "$tag"; }
  echo "$tc" > "$d/lean-toolchain"
  if ( cd "$d" && lake build repl ) > "$N4B/logs/repl.$key.log" 2>&1 && [ -x "$d/.lake/build/bin/repl" ]; then
    echo "$tag $tc" > "$N4B/done/repl.$key"; echo "$key: repl $tag"
  else
    echo "$key: repl $tag failed (log $N4B/logs/repl.$key.log)"
  fi
done


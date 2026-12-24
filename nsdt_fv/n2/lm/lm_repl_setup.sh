#!/usr/bin/env bash
# N2 lean-mlir prep: copy of nsdt_fv/c1/c1_repl_setup.sh with two changes: (1) the repl source is a local clone of
# C0's ~/c0/repl/src in $C1/git/repl (C1's script added git worktrees to ~/c0/repl/src, which this task must not
# modify); (2) tags_for has the lean-mlir@w1 toolchain (nightly-2025-01-26 = Lean 4.16.0 nightly). lean-mlir@w2 uses
# C0's c* REPL ~/c0/repl/lean-mlir (nightly-2025-12-01), as C1 did for every w2 snapshot (c1_check.repl_binary).
# leanprover-community/repl for the window-1 toolchain (pod side): the repl source at a tag close to the toolchain,
# built with the snapshot's exact toolchain written into its lean-toolchain; tags are tried in order until one
# builds. Done marker $C1/done/repl.<toolchain> holds the tag. Usage: lm_repl_setup.sh <toolchain>...
set -u
C1=${C1:-$HOME/n2/lm}; C0=${C0:-$HOME/c0}
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C1/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'
mkdir -p "$C1/repl" "$C1/done" "$C1/logs" "$C1/git"
SRC=$C1/git/repl
[ -d "$SRC/.git" ] || git clone -q "$C0/repl/src" "$SRC"
tags_for() {
  case "$1" in
    *nightly-2025-01-26) echo "v4.16.0-rc2 v4.16.0 v4.15.0" ;;
    *) echo "" ;;
  esac
}
for tc in "$@"; do
  key=${tc##*:}
  [ -e "$C1/done/repl.$key" ] && { echo "skip $key"; continue; }
  elan toolchain install "$tc" >/dev/null 2>&1 || true
  for tag in $(tags_for "$tc"); do
    git -C "$SRC" rev-parse -q --verify "refs/tags/$tag" >/dev/null || continue
    d=$C1/repl/$key
    rm -rf "$d"; git -C "$SRC" worktree prune
    git -C "$SRC" worktree add -q -f --detach "$d" "$tag" 2>/dev/null || { cp -r "$SRC" "$d" && git -C "$d" checkout -q "$tag"; }
    echo "$tc" > "$d/lean-toolchain"
    if ( cd "$d" && lake build repl ) > "$C1/logs/repl.$key.$tag.log" 2>&1 && [ -x "$d/.lake/build/bin/repl" ]; then
      echo "$tag $tc" > "$C1/done/repl.$key"; echo "$key: repl $tag"; break
    fi
    echo "$key: repl $tag failed"
  done
done

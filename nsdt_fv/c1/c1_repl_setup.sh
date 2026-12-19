#!/usr/bin/env bash
# C1: leanprover-community/repl for the window-1 toolchains (pod side), as c0_repl_setup.sh did for the c* toolchains:
# the repl source at a tag close to the toolchain, built with the snapshot's exact toolchain written into its
# lean-toolchain; tags are tried in order until one builds. The c* REPLs of C0 (~/c0/repl/<repo>) are reused for the
# window-2 snapshots. Done marker $C1/done/repl.<toolchain> holds the tag. Usage: c1_repl_setup.sh <toolchain>...
set -u
C1=${C1:-$HOME/c1}; C0=${C0:-$HOME/c0}
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C1/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'
mkdir -p "$C1/repl" "$C1/done" "$C1/logs"
tags_for() {
  case "$1" in
    *v4.6.0-rc1) echo "v4.6.0 v4.5.0" ;;
    *v4.8.0-rc2) echo "v4.8.0 v4.7.0" ;;
    *v4.20.1) echo "v4.21.0-rc3 v4.20.0 v4.19.0" ;;
    *) echo "" ;;
  esac
}
for tc in "$@"; do
  key=${tc##*:}
  [ -e "$C1/done/repl.$key" ] && { echo "skip $key"; continue; }
  elan toolchain install "$tc" >/dev/null 2>&1 || true
  for tag in $(tags_for "$tc"); do
    git -C "$C0/repl/src" rev-parse -q --verify "refs/tags/$tag" >/dev/null || continue
    d=$C1/repl/$key
    rm -rf "$d"; git -C "$C0/repl/src" worktree prune
    git -C "$C0/repl/src" worktree add -q -f --detach "$d" "$tag" 2>/dev/null || { cp -r "$C0/repl/src" "$d" && git -C "$d" checkout -q "$tag"; }
    echo "$tc" > "$d/lean-toolchain"
    if ( cd "$d" && lake build repl ) > "$C1/logs/repl.$key.$tag.log" 2>&1 && [ -x "$d/.lake/build/bin/repl" ]; then
      echo "$tag $tc" > "$C1/done/repl.$key"; echo "$key: repl $tag"; break
    fi
    echo "$key: repl $tag failed"
  done
done

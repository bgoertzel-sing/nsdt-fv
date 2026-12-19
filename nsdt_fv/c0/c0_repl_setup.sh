#!/usr/bin/env bash
# C0: build leanprover-community/repl once per shortlisted repository, with that repository's exact toolchain
# (the benchmark's build_config lean-toolchain), so the fast checker can run it under 'lake env' in the built
# repository. Tries the repl tags listed per repo in order until one builds. Pod side, everything under $C0/repl.
# Done marker: $C0/done/repl.<repo> (contains the tag used). Usage: c0_repl_setup.sh repo1 repo2 ...
set -u
C0=${C0:-$HOME/c0}
VSB=$C0/vsb
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C0/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'   # see c0_build.sh
mkdir -p "$C0/repl" "$C0/done" "$C0/logs"
tags_for() {
  case "$1" in
    clean) echo v4.24.0 ;;
    iris-lean) echo v4.26.0 ;;
    capless-lean) echo v4.21.0 ;;
    lean-formal-reasoning-program) echo "v4.9.0-rc1 v4.9.0 v4.8.0" ;;
    lean-mlir) echo "v4.27.0-rc1 v4.26.0" ;;
    *) echo "" ;;
  esac
}
[ -d "$C0/repl/src/.git" ] || git clone -q https://github.com/leanprover-community/repl "$C0/repl/src"
for repo in "$@"; do
  [ -e "$C0/done/repl.$repo" ] && { echo "skip $repo"; continue; }
  tc=$(tr -d '[:space:]' < "$VSB/build_config/$repo/lean-toolchain")
  elan toolchain install "$tc" >/dev/null 2>&1 || true
  for tag in $(tags_for "$repo"); do
    d=$C0/repl/$repo
    rm -rf "$d"; git -C "$C0/repl/src" worktree prune; git -C "$C0/repl/src" worktree add -q -f "$d" "$tag" 2>/dev/null \
      || { cp -r "$C0/repl/src" "$d" && git -C "$d" checkout -q "$tag"; }
    echo "$tc" > "$d/lean-toolchain"
    if ( cd "$d" && lake build repl ) > "$C0/logs/repl.$repo.$tag.log" 2>&1 && [ -x "$d/.lake/build/bin/repl" ]; then
      echo "$tag $tc" > "$C0/done/repl.$repo"; echo "$repo: repl $tag on $tc"; break
    fi
    echo "$repo: repl $tag failed on $tc"
  done
done

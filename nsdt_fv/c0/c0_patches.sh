#!/usr/bin/env bash
# C0: the post-build patches of VeriSoftBench's scripts/docker_repo_patches.sh (run by its setup_repos.sh after the
# builds), restricted to one shortlisted repository. The steps are copied from that script at 8f5e8b36 (sections
# 1, 1b, 2 clean; 3 lean-formal-reasoning-program; 6a, 6b lean-mlir; 7 iris-lean); the elan path in 6a is the pod's
# ~/.elan instead of /root/.elan. Credit: VeriSoftBench (utopia-group/VeriSoftBench, MIT).
# Usage: c0_patches.sh <repo>     Done marker: $C0/done/patch.<repo>; one CSV row in $C0/build_times.csv.
set -u
C0=${C0:-$HOME/c0}
REPOS_DIR=$C0/lean_repos
CONFIG_DIR=$C0/vsb/build_config
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C0/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'   # see c0_build.sh
repo=$1
start=$(date -u +%FT%TZ); s0=$(date +%s); rc=0
case "$repo" in
clean)
  python3 - "$REPOS_DIR/clean/Clean/Gadgets/Equality.lean" <<'EOF'
import sys
p = sys.argv[1]
old = '@[simps! (config := {isSimp := false, attrs := [`circuit_norm]})]'
new = '@[circuit_norm, simps! -isSimp]'
c = open(p).read()
if old in c:
    open(p, 'w').write(c.replace(old, new)); print('  Fixed simps! config')
else:
    print('  Pattern not found (may already be fixed)')
EOF
  cp "$CONFIG_DIR/clean/SourceSinkPath.lean" "$REPOS_DIR/clean/Clean/Utils/SourceSinkPath.lean"
  cd "$REPOS_DIR/clean" && timeout 900 lake build Clean.Utils.SourceSinkPath Clean.Gadgets.Equality Clean.Circuit \
    Clean.Types.U32 Clean.Types.U64 Clean.Table.Inductive Clean.Gadgets.ByteDecomposition.Theorems \
    Clean.Gadgets.Addition32.Addition32 Clean.Gadgets.BLAKE3.BLAKE3State Clean.Gadgets.BLAKE3.Permute \
    Clean.Gadgets.BLAKE3.Round Clean.Gadgets.Keccak.AbsorbBlock Clean.Gadgets.ByteDecomposition.ByteDecomposition
  rc=$? ;;
lean-formal-reasoning-program)
  cd "$REPOS_DIR/lean-formal-reasoning-program" && timeout 300 lake build Frap.SmallStep Frap.Equiv Frap.Trans
  rc=$? ;;
lean-mlir)
  NIGHTLY_TC="$HOME/.elan/toolchains/leanprover--lean4-nightly---nightly-2025-12-01"
  if [ -d "$NIGHTLY_TC" ] && ! "$NIGHTLY_TC/bin/cadical" --version > /dev/null 2>&1; then
    echo "bundled cadical does not run here (6a): building cadical 2.1.2"
    ( cd "$TMPDIR" && rm -rf cadical && git clone -q --depth 1 --branch rel-2.1.2 https://github.com/arminbiere/cadical.git \
      && cd cadical && ./configure && make -j12 && cp build/cadical "$NIGHTLY_TC/bin/cadical" ) || rc=1
  else
    echo "bundled cadical runs (6a skipped)"
  fi
  for f in Defs GoodFSM Tactic; do
    cp "$CONFIG_DIR/lean-mlir/MultiWidth/$f.lean" "$REPOS_DIR/lean-mlir/Blase/Blase/MultiWidth/$f.lean"
  done
  rm -rf "$REPOS_DIR/lean-mlir/Blase/.lake/build/lib/Blase/MultiWidth/" "$REPOS_DIR/lean-mlir/.lake/build/lib/Blase/MultiWidth/"
  cd "$REPOS_DIR/lean-mlir" && timeout 600 lake build Blase.Fast.BitStream Blase.Fast.Defs Blase.Fast.Circuit \
    Blase.Fast.FiniteStateMachine Blase.AutoStructs.FiniteStateMachine Blase.MultiWidth.Defs Blase.MultiWidth.GoodFSM \
    Blase.MultiWidth.Tactic Blase.MultiWidth.Preprocessing Blase.MultiWidth.OfExpr SSA.Projects.CIRCT.Stream.Stream \
    SSA.Projects.CIRCT.Stream.WeakBisim || rc=$?
  ;;
iris-lean)
  cp "$CONFIG_DIR/iris-lean/DFrac.lean" "$REPOS_DIR/iris-lean/src/Iris/Algebra/DFrac.lean"
  cd "$REPOS_DIR/iris-lean" && timeout 120 lake build Iris.Algebra.DFrac
  rc=$? ;;
*) echo "no patches for $repo" ;;
esac
echo "$repo,patches,$start,$(date -u +%FT%TZ),$(( $(date +%s) - s0 )),$rc" >> "$C0/build_times.csv"
[ $rc -eq 0 ] && touch "$C0/done/patch.$repo"
exit $rc

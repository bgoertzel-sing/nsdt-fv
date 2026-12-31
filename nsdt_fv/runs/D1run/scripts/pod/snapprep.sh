#!/bin/bash
# answer-2: own snapshot dir ~/d1/snap; real copy of iris-lean@w1; build 3 Std tactic modules only.
set -u
export PATH=~/.elan/bin:$PATH GIT_ALLOW_PROTOCOL=file ELAN_NO_UPDATE=1
L=~/d1/snapprep; mkdir -p $L; exec > $L/prep.log 2>&1
echo "start $(date -u +%FT%TZ)"; df -h ~ | tail -1
SRC=~/c1/snap/iris-lean@w1; D=~/d1/snap
[ -e $D ] && { echo "ABORT: $D exists"; exit 2; }
sums() { (cd "$1" && find . -type f -not -path '*/.lake/build/*' -not -name '*.olean' -not -name '*.ilean' -not -name '*.trace' -not -name '*.hash' -not -name '*.lock' -not -path './.lake/lakefile.olean*' | LC_ALL=C sort | xargs -d '\n' sha256sum); }
sums $SRC > $L/src_before.sha256
mkdir -p $D; cp -a $SRC $D/iris-lean@w1
for s in ~/c1/snap/*; do b=$(basename "$s"); [ "$b" = iris-lean@w1 ] || ln -s "$s" "$D/$b"; done
ls -la $D
sums $D/iris-lean@w1 > $L/copy_before.sha256
cmp <(cut -c1-64,66- $L/src_before.sha256) <(cut -c1-64,66- $L/copy_before.sha256) && echo "copy==src (non-build files)"
elan toolchain list; cat $D/iris-lean@w1/lean-toolchain
cd $D/iris-lean@w1
t0=$(date +%s)
timeout 3600 lake build Std.Tactic.Omega Std.Tactic.LibrarySearch Std.Tactic.Simpa; echo "lake rc=$? secs=$(( $(date +%s)-t0 ))"
cd ~
sums $D/iris-lean@w1 > $L/copy_after.sha256
sums $SRC > $L/src_after.sha256
cmp $L/copy_before.sha256 $L/copy_after.sha256 && echo "copy unchanged by build (non-build files)"
cmp $L/src_before.sha256 $L/src_after.sha256 && echo "shared snapshot unchanged"
wc -l $L/*.sha256; sha256sum $L/*.sha256
ls $D/iris-lean@w1/.lake/packages/std/.lake/build/lib/Std/Tactic/ | grep -E '^(Omega|LibrarySearch|Simpa)\.olean'
echo PREPDONE

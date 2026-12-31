#!/bin/bash
# read-only: ~/d1/snap/iris-lean@w1 and ~/c1/snap/iris-lean@w1 non-build files vs the 08:46Z sums
O=~/d1s0/recover; date -u +%FT%TZ > $O/snapcheck.started
(cd ~/d1/snap/iris-lean@w1 && sha256sum -c --quiet ~/d1/snapprep/copy_after.sha256 > $O/snapcheck_copy.txt 2>&1; echo "copy rc=$? $(date -u +%FT%TZ)" >> $O/snapcheck.txt)
(cd ~/c1/snap/iris-lean@w1 && sha256sum -c --quiet ~/d1/snapprep/src_after.sha256 > $O/snapcheck_src.txt 2>&1; echo "src rc=$? $(date -u +%FT%TZ)" >> $O/snapcheck.txt)
ls ~/d1/snap/iris-lean@w1/.lake/packages/std/.lake/build/lib/Std/Tactic/ | grep -E '^(Omega|LibrarySearch|Simpa)\.olean' >> $O/snapcheck.txt
echo DONE >> $O/snapcheck.txt

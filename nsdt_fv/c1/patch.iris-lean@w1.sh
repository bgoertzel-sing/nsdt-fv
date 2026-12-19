#!/usr/bin/env bash
# Build fix for iris-lean@w1 (b5ceb62e): its lakefile declares 'lean_lib iris' but the root file is src/Iris.lean.
# On a case-insensitive filesystem (where the project was developed) the two coincide; on the pod's Linux volume the
# default target fails with "'iris': no such file or directory". The library is renamed to its file's case. No
# source file is changed.
sed -i 's/^lean_lib iris$/lean_lib Iris/' lakefile.lean
grep -n '^lean_lib' lakefile.lean

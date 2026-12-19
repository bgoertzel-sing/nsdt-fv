#!/usr/bin/env bash
# Build fix for clean@w2 (c* = a134f91f in the benchmark's environment). The benchmark's build_config overlay pins a
# newer Mathlib, whose Simps.Config no longer has the 'attrs' field, so Clean/Gadgets/Equality.lean does not compile
# and every module that imports Clean.Circuit fails. VeriSoftBench's own scripts/docker_repo_patches.sh (section 1,
# at 8f5e8b36) rewrites that one attribute; the same rewrite is applied here (as C0's c0_patches.sh did). Its other
# clean step (copying SourceSinkPath.lean from a later branch) is not applied: that file is not part of commit c*, and
# the snapshot is the repository at its commit. Credit: VeriSoftBench (MIT).
python3 - Clean/Gadgets/Equality.lean <<'EOF'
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

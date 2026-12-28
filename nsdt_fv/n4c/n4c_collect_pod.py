#!/usr/bin/env python3
"""N4C collect (Ilya's pod side): N4B's n4b_collect_pod.py, unchanged, run for the root ~/n4c (or $N4C_ROOT), whose
prep, stream, sets and canary are links to N4B's (n4c_podprep.sh). Writes ~/n4c/collect/: per-sample outcomes without
text (ids and non-standard axiom names hashed), sets_public.json, extract.json and guard.json (ids hashed), canary.json
(hashed), unit_times.json, gen_cfg/*.json, train_<order>_<stage>.json. The 8B unit times and configs come from the
rented pod through n4c_sync.sh (copied into ~/n4c/run by n4c_collect.sh before this runs)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / 'n4b' / 'bin'))
import n4b_collect_pod as M  # noqa: E402

M.N = Path(os.environ.get('N4C_ROOT', Path.home() / 'n4c'))
M.C = M.N / 'collect'

if __name__ == '__main__':
    M.main()

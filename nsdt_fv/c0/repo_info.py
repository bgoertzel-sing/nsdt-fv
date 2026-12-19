#!/usr/bin/env python3
"""Print repos.json entries and build_config files for the given repositories (pod side)."""
import json, os, sys
vsb = os.path.expanduser(os.environ.get('VSB', '~/c0/vsb'))
d = json.load(open(os.path.join(vsb, 'repos.json')))['repos']
for r in sys.argv[1:]:
    cfg = os.path.join(vsb, 'build_config', r)
    print(r, d.get(r), sorted(os.listdir(cfg)) if os.path.isdir(cfg) else 'NO build_config')

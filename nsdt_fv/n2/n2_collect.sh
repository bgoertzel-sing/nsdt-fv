#!/usr/bin/env bash
# N2 collection (pop-os, from the repository root): export the per-sample outcomes on the pod (n2_units.py outcomes,
# no text) and copy what the repository keeps into nsdt_fv/runs/N2: outcomes, canary, guard, prep hashes, unit times,
# configs, check summaries, driver/unit logs (tails), env; pod_outputs.sha256 lists the pod-side files that stay there.
set -u
R=nsdt_fv/runs/N2; J="bash nsdt_fv/c0/jhssh.sh"
mkdir -p $R/pod $R/pod/cfg $R/pod/logs $R/pod/check
$J 'cd ~/n2 && /home/jovyan/c2/venv/bin/python bin/n2_units.py outcomes ~/n2/commit && cd ~/n2 && tar czf ~/n2/commit/bundle.tgz commit/outcomes.jsonl.gz commit/canary.json prep/guard.json prep/prep_files.sha256 g1/unit_times.json g1/cfg/*.json g1/check/*/summary.json logs/queue.driver.log logs/checkloop.driver.log logs/memguard.log logs/ka_pod.log logs/prep.log logs/prep_manual.log g1/logs 2>/dev/null; sha256sum ~/n2/commit/bundle.tgz; find ~/n2/g1/gens ~/n2/prep -type f | sort | xargs sha256sum > ~/n2/commit/pod_outputs.sha256; wc -l ~/n2/commit/pod_outputs.sha256'
$J 'cat ~/n2/commit/bundle.tgz' > /tmp/n2_bundle.tgz
$J 'cat ~/n2/commit/pod_outputs.sha256' > $R/pod_outputs.sha256
want=$($J 'sha256sum ~/n2/commit/bundle.tgz' | cut -d' ' -f1); got=$(sha256sum /tmp/n2_bundle.tgz | cut -d' ' -f1)
[ "$want" = "$got" ] || { echo "bundle checksum mismatch"; exit 1; }
tmp=$(mktemp -d); tar xzf /tmp/n2_bundle.tgz -C $tmp
cp $tmp/commit/outcomes.jsonl.gz $tmp/commit/canary.json $R/
cp $tmp/prep/guard.json $R/guard.json; cp $tmp/prep/prep_files.sha256 $R/prep_files.sha256
cp $tmp/g1/unit_times.json $R/unit_times.json
cp $tmp/g1/cfg/*.json $R/pod/cfg/ 2>/dev/null
for d in $tmp/g1/check/*/; do u=$(basename $d); [ -e $d/summary.json ] && cp $d/summary.json $R/pod/check/summary.$u.json; done
cp $tmp/logs/*.log $R/pod/logs/ 2>/dev/null
for f in $tmp/g1/logs/*.log; do tail -c 200000 $f > $R/pod/logs/unit.$(basename $f); done
rm -rf $tmp
echo collected

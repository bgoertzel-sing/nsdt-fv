#!/usr/bin/env bash
# N3 collection (pop-os, from the repository root): export the per-sample outcomes on the pod (n3_units.py outcomes, no
# text) and copy what the repository keeps into nsdt_fv/runs/N3: outcomes, canary, guard, prep hashes, unit times,
# configs, training logs (done.json), check summaries, driver/unit logs (tails); pod_outputs.sha256 lists the pod-side
# files that stay there (generations with text, adapters, prompts).
set -u
R=nsdt_fv/runs/N3; J="bash nsdt_fv/c0/jhssh.sh"
mkdir -p $R/pod $R/pod/cfg $R/pod/logs $R/pod/check $R/pod/train
$J 'cd ~/n3 && /home/jovyan/c2/venv/bin/python bin/n3_units.py outcomes ~/n3/commit && cd ~/n3 && for d in run/adapters/seed*/s*; do [ -e $d/done.json ] && mkdir -p commit/train && cp $d/done.json commit/train/$(echo $d | cut -d/ -f3)_$(basename $d).json; done; tar czf ~/n3/commit/bundle.tgz commit/outcomes.jsonl.gz commit/canary.json commit/train prep/guard.json prep/prep_files.sha256 run/unit_times.json run/cfg/*.json run/check/*/summary.json logs/queue.driver.log logs/checkloop.driver.log logs/memguard.log logs/ka_pod.log logs/prep.log run/logs 2>/dev/null; sha256sum ~/n3/commit/bundle.tgz; find ~/n3/run/gens ~/n3/run/adapters ~/n3/prep -type f | sort | xargs sha256sum > ~/n3/commit/pod_outputs.sha256; wc -l ~/n3/commit/pod_outputs.sha256'
$J 'cat ~/n3/commit/bundle.tgz' > /tmp/n3_bundle.tgz
$J 'cat ~/n3/commit/pod_outputs.sha256' > $R/pod_outputs.sha256
want=$($J 'sha256sum ~/n3/commit/bundle.tgz' | cut -d' ' -f1); got=$(sha256sum /tmp/n3_bundle.tgz | cut -d' ' -f1)
[ "$want" = "$got" ] || { echo "bundle checksum mismatch"; exit 1; }
tmp=$(mktemp -d); tar xzf /tmp/n3_bundle.tgz -C $tmp
cp $tmp/commit/outcomes.jsonl.gz $tmp/commit/canary.json $R/
cp $tmp/commit/train/*.json $R/pod/train/ 2>/dev/null
cp $tmp/prep/guard.json $R/guard.json; cp $tmp/prep/prep_files.sha256 $R/prep_files.sha256
cp $tmp/run/unit_times.json $R/unit_times.json
cp $tmp/run/cfg/*.json $R/pod/cfg/ 2>/dev/null
for d in $tmp/run/check/*/; do u=$(basename $d); [ -e $d/summary.json ] && cp $d/summary.json $R/pod/check/summary.$u.json; done
cp $tmp/logs/*.log $R/pod/logs/ 2>/dev/null
for f in $tmp/run/logs/*.log; do tail -c 200000 $f > $R/pod/logs/unit.$(basename $f); done
rm -rf $tmp
echo collected

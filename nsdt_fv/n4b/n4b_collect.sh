#!/usr/bin/env bash
# N4B collection (pop-os, from the repository root): n4b_collect_pod.py on the pod (per-sample outcomes without text, ids
# and non-standard axiom names hashed; bookkeeping), copied into nsdt_fv/runs/N4B/pod after a checksum check, plus
# pod_outputs.sha256 listing the pod-side files that stay there (generations with text, adapters, prompts, extraction).
set -u
R=nsdt_fv/runs/N4B; J="bash nsdt_fv/c0/jhssh.sh"
$J 'rm -rf ~/n4b/collect && /home/jovyan/c2/venv/bin/python ~/n4b/bin/n4b_collect_pod.py && cp ~/n4b/logs/queue.driver.log ~/n4b/logs/checkloop.driver.log ~/n4b/collect/ && (cat ~/n4b/logs/memguard.log 2>/dev/null | tail -50 > ~/n4b/collect/memguard.log) && for d in ~/n4b/run/check/*/; do [ -e $d/summary.json ] && cp $d/summary.json ~/n4b/collect/check_summary.$(basename $d).json; done; cd ~/n4b && tar czf ~/n4b/collect.tgz collect && find ~/n4b/run/gens ~/n4b/run/adapters ~/n4b/prep ~/n4b/stream -type f | sort | xargs sha256sum > ~/n4b/pod_outputs.sha256' || { echo "pod collect failed"; exit 1; }
$J 'cat ~/n4b/collect.tgz' > /tmp/n4b_collect.tgz
want=$($J 'sha256sum ~/n4b/collect.tgz' | cut -d' ' -f1); got=$(sha256sum /tmp/n4b_collect.tgz | cut -d' ' -f1)
[ "$want" = "$got" ] || { echo "bundle checksum mismatch"; exit 1; }
rm -rf $R/pod; mkdir -p $R/pod; tmp=$(mktemp -d); tar xzf /tmp/n4b_collect.tgz -C $tmp && cp -r $tmp/collect/. $R/pod/ && rm -rf $tmp
$J 'cat ~/n4b/pod_outputs.sha256' | sed 's#/home/jovyan/##' > $R/pod_outputs.sha256
echo "collected bundle $got"


#!/usr/bin/env bash
# N4C collection (pop-os, from the repository root), after the final copy off the rented pod. 1. The rented pod's
# bookkeeping (run/cfg, run/unit_times.json, adapters' done.json) from $N4C_LOCAL/final is pushed into ~/n4c/run on Ilya's
# pod; 2. n4c_collect_pod.py there (per-sample outcomes without text, ids and non-standard axiom names hashed); 3. the
# bundle is copied into nsdt_fv/runs/N4C/pod after a checksum check, with the check loop's and queue's logs, the check
# summaries, and pod_outputs.sha256 (checksums of the files that stay off the repository: generations with text, adapters).
set -u
R=nsdt_fv/runs/N4C; J="bash nsdt_fv/c0/jhssh.sh"
L=${N4C_LOCAL:-/home/openclaw/research-agent/projects/nsdt-fv/artifacts/N4C}
F=$L/final
[ -d $F/run ] || { echo "no final copy in $F"; exit 1; }
tar czf /tmp/n4c_book.tgz -C $F run/cfg run/unit_times.json $(cd $F && find run/adapters -name done.json) logs/queue.driver.log
$J 'mkdir -p ~/n4c/incoming && cat > ~/n4c/incoming/book.tgz' < /tmp/n4c_book.tgz
[ "$($J 'sha256sum ~/n4c/incoming/book.tgz' | cut -d' ' -f1)" = "$(sha256sum /tmp/n4c_book.tgz | cut -d' ' -f1)" ] || { echo "book checksum mismatch"; exit 1; }
$J 'cd ~/n4c && tar xzf incoming/book.tgz && rm -rf collect && /home/jovyan/c2/venv/bin/python ~/n4c/bin/n4c_collect_pod.py && cp ~/n4c/logs/queue.driver.log ~/n4c/logs/checkloop.driver.log ~/n4c/collect/ && (tail -50 ~/n4c/logs/memguard.log > ~/n4c/collect/memguard.log 2>/dev/null; true) && for d in ~/n4c/run/check/*/; do [ -e $d/summary.json ] && cp $d/summary.json ~/n4c/collect/check_summary.$(basename $d).json; done; cd ~/n4c && tar czf ~/n4c/collect.tgz collect' || { echo "pod collect failed"; exit 1; }
$J 'cat ~/n4c/collect.tgz' > /tmp/n4c_collect.tgz
want=$($J 'sha256sum ~/n4c/collect.tgz' | cut -d' ' -f1); got=$(sha256sum /tmp/n4c_collect.tgz | cut -d' ' -f1)
[ "$want" = "$got" ] || { echo "bundle checksum mismatch"; exit 1; }
rm -rf $R/pod; mkdir -p $R/pod; tmp=$(mktemp -d); tar xzf /tmp/n4c_collect.tgz -C $tmp && cp -r $tmp/collect/. $R/pod/ && rm -rf $tmp
( cd $F && find run -type f ! -path 'run/logs/*' | sort | xargs sha256sum ) > $R/pod_outputs.sha256
echo "collected bundle $got"

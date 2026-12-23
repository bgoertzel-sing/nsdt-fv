#!/usr/bin/env bash
# pop-os side: copy ~/c3/commit from the pod into nsdt_fv/runs/C3 (tar over the jh SSH alias), then write SHA256SUMS.
set -u
here=$(cd "$(dirname "$0")" && pwd); D=$here/../runs/C3
mkdir -p $D
bash $here/../c0/jhssh.sh 'cd ~/c3/commit && tar czf - .' > /tmp/c3_commit.tgz || exit 1
tar xzf /tmp/c3_commit.tgz -C $D || exit 1
(cd $D && find . -type f ! -name SHA256SUMS ! -path './popos/keepalive.log' ! -path './popos/podup.log*' | sort | xargs sha256sum > SHA256SUMS)
echo "collected $(wc -l < $D/SHA256SUMS) files"

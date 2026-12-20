#!/usr/bin/env bash
# pop-os side: copy local files to a pod directory over the jh SSH alias and verify their sha256 on the pod.
# jhssh.sh retries a failed connect, and a retry has no stdin left, so the copy is retried here as a whole until the
# pod's checksums match.   Usage: jhput.sh <remote dir> <file>...
set -u
here=$(cd "$(dirname "$0")/../c0" && pwd)
dst=$1; shift
for f in "$@"; do
  want=$(sha256sum "$f" | cut -d' ' -f1); b=$(basename "$f")
  for a in 1 2 3 4 5; do
    bash "$here/jhssh.sh" "mkdir -p $dst && cat > $dst/$b.part && mv $dst/$b.part $dst/$b" < "$f"
    got=$(bash "$here/jhssh.sh" "sha256sum $dst/$b" | cut -d' ' -f1)
    [ "$got" = "$want" ] && { echo "put $b ok"; break; }
    echo "put $b: checksum mismatch (attempt $a)"; sleep 3
  done
  [ "$got" = "$want" ] || { echo "put $b FAILED"; exit 1; }
done

#!/usr/bin/env bash
# Run podup.sh every 15 minutes while $STOPFILE is absent (pop-os side, during long jobs).
set -u
here=$(cd "$(dirname "$0")" && pwd)
STOPFILE=${STOPFILE:-./podwatch.stop}
while [ ! -e "$STOPFILE" ]; do
  bash "$here/podup.sh" watch15 || echo "$(date -u +%FT%TZ) podwatch: podup exit $?" >> "${PODUP_LOG:-./podup.log}"
  for i in $(seq 1 90); do [ -e "$STOPFILE" ] && break; sleep 10; done
done

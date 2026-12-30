#!/bin/bash
# ssh to the pod with retry on connect failure (rc 255; ~half of connections time out at connect after the 22:45Z restart)
for i in 1 2 3 4 5 6 7 8; do timeout ${PJ_T:-90} ssh -n -o ConnectTimeout=10 -o ServerAliveInterval=10 jh "$@"; rc=$?; [ $rc -ne 255 ] && exit $rc; sleep 2; done; exit 255

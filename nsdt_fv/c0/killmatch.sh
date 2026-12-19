#!/usr/bin/env bash
# Pod side: kill processes whose command line matches an extended regex, never this script or its parent shell.
# Usage: killmatch.sh <regex> [signal]
pat=$1; sig=${2:-TERM}
ps -eo pid=,args= | while read -r pid args; do
  [ "$pid" = "$$" ] || [ "$pid" = "$PPID" ] && continue
  case "$args" in *killmatch.sh*) continue ;; esac
  if echo "$args" | grep -Eq -- "$pat"; then echo "kill -$sig $pid $(echo "$args" | cut -c1-90)"; kill -"$sig" "$pid" 2>/dev/null; fi
done

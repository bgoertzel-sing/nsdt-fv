#!/usr/bin/env bash
# Pod side: launch one C0 job detached (setsid, own log), unless a process of that job is already running.
# The match is anchored at the start of the command line, so it never matches the shell that runs this launcher.
# Usage: launch.sh <name> <command...>      log: ~/c0/logs/<name>.driver.log
name=$1; shift
if pgrep -f "^(bash|python3) /home/jovyan/c0/bin/$name" >/dev/null; then echo "$name already running"; exit 0; fi
cd ~/c0 && setsid nohup "$@" </dev/null >> ~/c0/logs/$name.driver.log 2>&1 &
sleep 1; pgrep -f "^(bash|python3) /home/jovyan/c0/bin/$name" >/dev/null && echo "$name launched" || echo "$name NOT running"

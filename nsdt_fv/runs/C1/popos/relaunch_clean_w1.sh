#!/usr/bin/env bash
# one-off (C1): record the interrupted first extraction run of clean@w1 and relaunch the queue
K=$(date -u +%FT%TZ); S=$(date -u -r ~/c1/out/clean@w1/modules.json +%FT%TZ)
python3 - "$S" "$K" <<'EOF'
import json, sys, datetime as d
s, k = sys.argv[1], sys.argv[2]
f = lambda x: d.datetime.fromisoformat(x.replace('Z', '+00:00'))
json.dump([{'start': s, 'end': k, 'seconds': (f(k) - f(s)).total_seconds(),
            'note': 'first run, stopped to replace the memory guard (memory.current counted the page cache); start = modules.json mtime, end = when the restart was prepared'}],
          open('/home/jovyan/c1/out/clean@w1/invocations.json', 'w'), indent=1)
EOF
cat ~/c1/out/clean@w1/invocations.json
for f in ~/c1/out/clean@w1/*/; do for j in "$f"*.jsonl; do m=${j%.jsonl}; [ -e "$m.done" ] || rm -f "$j" "$m.err"; done; done
cd ~/c1 && (setsid nohup bash /home/jovyan/c1/bin/c1_queue.sh lean-formal-reasoning-program@w1 capless-lean@w1 iris-lean@w1 clean@w1 iris-lean@w2 capless-lean@w2 lean-formal-reasoning-program@w2 clean@w2 </dev/null >> ~/c1/logs/c1_queue.driver.log 2>&1 &)
sleep 2; pgrep -f "^bash /home/jovyan/c1/bin/c1_queue.sh" >/dev/null && echo queue-running

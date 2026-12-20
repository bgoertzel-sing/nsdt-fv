#!/usr/bin/env bash
# C3 order step 1, decision and launch (pod side): the answer cap is the smallest of 4,096 / 6,144 / 8,192 whose
# 16-prompt check (c3_capcheck.sh) has under 10% cut answers in both forms (reasoning + answer for C2b, no reasoning
# for C3). Runs the check for the next cap when needed, writes ~/c3/cap.json, then launches the GPU queue and the check
# loop (setsid, own driver logs in ~/c3/logs).
set -u
C3=$HOME/c3; B=$C3/bin; PY=$HOME/c2/venv/bin/python
cd $C3
log() { echo "$(date -u +%FT%TZ) $*"; }
# a cap check already running (started by hand) finishes first
while pgrep -f "^bash /home/jovyan/c3/bin/c3_capcheck.sh" >/dev/null; do sleep 20; done
for cap in 4096 6144 8192; do
  if [ ! -e capcheck/summary.think_$cap.json ] || [ ! -e capcheck/summary.nothink_$cap.json ]; then
    log "cap check $cap"; bash $B/c3_capcheck.sh $cap >> logs/capcheck_$cap.log 2>&1
  fi
  ok=$($PY - $cap <<'EOF'
import json, sys
cap = sys.argv[1]
s = [json.load(open(f'capcheck/summary.{f}_{cap}.json')) for f in ('think', 'nothink')]
print(int(all(x['samples'] == 128 and x['answer_cut_share'] < 0.10 for x in s)))
EOF
)
  log "cap $cap: under 10% in both forms = $ok"
  if [ "$ok" = 1 ]; then
    $PY - $cap <<'EOF'
import json, sys, time
cap = int(sys.argv[1])
cands = {}
for c in (4096, 6144, 8192):
    try:
        cands[c] = {f: json.load(open(f'capcheck/summary.{f}_{c}.json'))['answer_cut_share'] for f in ('think', 'nothink')}
    except FileNotFoundError:
        pass
json.dump({'answer_cap': cap, 'rule': 'smallest of 4096/6144/8192 with answer_cut_share < 0.10 in both forms on the 16-prompt check',
           'checked': cands, 'decided_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}, open('cap.json', 'w'), indent=1)
EOF
    log "cap.json written: $cap"
    (setsid nohup bash $B/c3_queue.sh </dev/null >> logs/queue.driver.log 2>&1 &)
    sleep 5
    (setsid nohup bash $B/c3_checkloop.sh </dev/null >> logs/checkloop.driver.log 2>&1 &)
    log "queue and check loop launched"; exit 0
  fi
done
log "no cap under 10% up to 8192: not launching"; exit 1

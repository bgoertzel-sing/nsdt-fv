#!/usr/bin/env bash
# N1 pod queue (order t-2026-12-23-nsdt-fv-n1-plan-extract): extraction of the finer obligations, manifest/guard,
# the seeded-200 recheck in a fresh process, and its summary. Resumable: each step is skipped when its done marker
# exists; extraction and recheck resume from their rows.jsonl. No GPU.
# Start: setsid nohup bash ~/n1/bin/n1_queue.sh >> ~/n1/logs/queue.log 2>&1 < /dev/null &
set -u
N=$HOME/n1; B=$N/bin; D=$N/done; mkdir -p $D $N/logs
ts() { date -u +%FT%TZ; }
step() { echo "$(ts) start $1"; }
if [ ! -e $D/extract ]; then
  step extract
  python3 $B/n1_finer.py extract --out $N/extract --workers ${N1_WORKERS:-8} > $N/logs/extract.log 2>&1
  [ -e $N/extract/complete ] && touch $D/extract || { echo "$(ts) extract incomplete"; exit 1; }
fi
if [ ! -e $D/manifest ]; then
  step manifest
  python3 $B/n1_collect.py manifest --extract $N/extract --out $N/commit > $N/logs/manifest.log 2>&1 && touch $D/manifest || { echo "$(ts) manifest failed"; exit 1; }
fi
if [ ! -e $D/recheck ]; then
  step recheck
  python3 $B/n1_finer.py recheck --items $N/commit/recheck_jobs.jsonl --out $N/recheck --workers 6 > $N/logs/recheck.log 2>&1
  [ -e $N/recheck/complete ] && touch $D/recheck || { echo "$(ts) recheck incomplete"; exit 1; }
fi
if [ ! -e $D/recheck_summary ]; then
  step recheck_summary
  python3 $B/n1_collect.py recheck --recheck $N/recheck --out $N/commit > $N/logs/recheck_summary.log 2>&1 && touch $D/recheck_summary
fi
touch $D/final
echo "$(ts) queue finished"

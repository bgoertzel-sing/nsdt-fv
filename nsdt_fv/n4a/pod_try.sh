#!/usr/bin/env bash
# N4A step 2 (pod side, CPU only): for one candidate, build the repository at one commit and try ONE extraction module
# with ntp-toolkit and with the plan's Appendix A fallback extractor (n4a/fallback_extract_n4a.lean: one-line port to v4.3x). Cloned code is untrusted: this runs only on the pod.
# Everything under $N4A (default ~/n4a); resumable: each step has a done marker, the build has a 2-hour cap.
#   pod_try.sh <name> <url> <subdir|.> <commit> <Module>
# Rows: $N4A/out/<name>/result.json (one per candidate), $N4A/build_times.csv; logs in $N4A/logs/<name>.*.log.
# Build steps as C1 (c1/c1_build.sh): git worktree at the commit, the repository's own lean-toolchain and lake-manifest,
# prefetch_revs.py, 'lake exe cache get' when Mathlib is a dependency, 'lake build' (default targets). The toolkit is
# compiled inside the snapshot as at C1 (c1/c1_toolkit.sh: TrainingData + scripts injected as lean_lib/lean_exe, the
# original lakefile restored afterwards), trying toolkit commits newest first.
set -u
N4A=${N4A:-$HOME/n4a}
name=$1; url=$2; sub=$3; commit=$4; mod=$5
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$N4A/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'
mkdir -p "$N4A/git" "$N4A/snap" "$N4A/done" "$N4A/logs" "$N4A/out/$name" "$TMPDIR"
OUT=$N4A/out/$name; LOG=$N4A/logs/$name
CSV=$N4A/build_times.csv
[ -f "$CSV" ] || echo "name,commit,toolchain,step,start_utc,seconds,exit" > "$CSV"
ts() { date -u +%FT%TZ; }
row() { echo "$name,$commit,$tc,$1,$2,$3,$4" >> "$CSV"; }
tc=?
# 1. clone + worktree
if [ ! -e "$N4A/done/$name.checkout" ]; then
  [ -d "$N4A/git/$name/.git" ] || git clone -q "$url" "$N4A/git/$name" > "$LOG.clone.log" 2>&1
  git -C "$N4A/git/$name" worktree prune
  [ -d "$N4A/snap/$name" ] || git -C "$N4A/git/$name" worktree add -q -f --detach "$N4A/snap/$name" "$commit" >> "$LOG.clone.log" 2>&1 \
    || { echo "checkout failed" >> "$LOG.clone.log"; echo '{"stage":"checkout","ok":false}' > "$OUT/result.json"; exit 1; }
  touch "$N4A/done/$name.checkout"
fi
d=$N4A/snap/$name/$sub
cd "$d" || exit 1
tc=$(tr -d '[:space:]' < lean-toolchain)
# 2. build (2-hour cap on cache + build together)
if [ ! -e "$N4A/done/$name.build" ]; then
  s0=$(date +%s); st=$(ts)
  elan toolchain install "$tc" > "$LOG.build.log" 2>&1
  python3 "$HOME/c0/bin/prefetch_revs.py" . >> "$LOG.build.log" 2>&1
  row deps "$st" $(( $(date +%s) - s0 )) $?
  s1=$(date +%s); st=$(ts); rc_cache=na
  if grep -q '"mathlib"' lake-manifest.json 2>/dev/null; then
    timeout 3600 lake exe cache get >> "$LOG.build.log" 2>&1; rc_cache=$?
    row cache "$st" $(( $(date +%s) - s1 )) $rc_cache
  fi
  left=$(( 7200 - ($(date +%s) - s0) )); [ $left -lt 60 ] && left=60
  s2=$(date +%s); st=$(ts)
  timeout $left lake build >> "$LOG.build.log" 2>&1; rc_build=$?
  row build "$st" $(( $(date +%s) - s2 )) $rc_build
  total=$(( $(date +%s) - s0 ))
  nole=$(find .lake/build -name '*.olean' 2>/dev/null | wc -l)
  echo "{\"toolchain\":\"$tc\",\"rc_cache\":\"$rc_cache\",\"rc_build\":$rc_build,\"build_s\":$(( $(date +%s) - s2 )),\"total_s\":$total,\"project_oleans\":$nole,\"timed_out\":$([ $rc_build -eq 124 ] && echo true || echo false)}" > "$OUT/build.json"
  touch "$N4A/done/$name.build"
fi
# 3. extraction of one module: build it, then the fallback extractor, then ntp-toolkit (full_proof_training_data)
if [ ! -e "$N4A/done/$name.extract" ]; then
  s0=$(date +%s)
  # the queue may have removed .lake/packages to save space: fetch them and the Mathlib cache again before building
  if [ ! -d .lake/packages ] || { grep -q '"mathlib"' lake-manifest.json 2>/dev/null && [ ! -d .lake/packages/mathlib ]; }; then
    python3 "$HOME/c0/bin/prefetch_revs.py" . > "$LOG.mod.log" 2>&1
    grep -q '"mathlib"' lake-manifest.json 2>/dev/null && timeout 3600 lake exe cache get >> "$LOG.mod.log" 2>&1
  fi
  timeout 3600 lake build "$mod" >> "$LOG.mod.log" 2>&1; rc_mod=$?
  # fallback (Appendix A): one process importing the module
  s1=$(date +%s)
  timeout 1800 lake env lean --run "$N4A/bin/fallback_extract_n4a.lean" "$OUT/fallback.jsonl" "$mod" > "$LOG.fallback.log" 2>&1; rc_fb=$?
  fb_s=$(( $(date +%s) - s1 ))
  fb_end=$(tail -c 300 "$OUT/fallback.jsonl" 2>/dev/null | grep -c '"rec":"end"')
  # theorem records of the module that are not auxiliary (proof_/match_/internal names) and have a source range
  # (generated equation/induction lemmas have none): the whole-proof obligations
  read -r fb_thm fb_thm_mod < <(python3 -c "
import json, sys
a = m = 0
for l in open(sys.argv[1], errors='replace'):
    try: r = json.loads(l)
    except ValueError: continue
    if r.get('rec') == 'const' and r.get('kind') == 'theorem':
        a += 1
        m += (not r.get('aux')) and bool(r.get('range')) and r.get('module') == sys.argv[2]
print(a, m)" "$OUT/fallback.jsonl" "$mod" 2>/dev/null || echo 0 0)
  # ntp-toolkit, newest commits first; lakefile restored afterwards
  TK=$HOME/c1/git/ntp-toolkit
  git -C "$TK" fetch -q origin 2>/dev/null
  lf=lakefile.lean; [ -f "$lf" ] || lf=lakefile.toml
  cp "$lf" "$OUT/lakefile.orig"
  tk_ok=false; tk_commit=none; tk_lines=0; tk_s=0; tk_tried=""
  for c in $(git -C "$TK" log --format=%h -n 1 origin/HEAD 2>/dev/null); do   # newest commit only (the 4 newest all failed on v4.36: new Info constructors, DocGen4 import)
    tk_tried="$tk_tried $c"
    rm -rf ntp; mkdir -p ntp
    git -C "$TK" archive "$c" TrainingData TrainingData.lean scripts | tar x -C ntp
    [ -f ntp/scripts/full_proof_training_data.lean ] || continue
    cp "$OUT/lakefile.orig" "$lf"
    if [ "${lf##*.}" = toml ]; then
      printf '\n[[lean_lib]]\nname = "TrainingData"\nsrcDir = "ntp"\n\n[[lean_exe]]\nname = "full_proof_training_data"\nroot = "scripts.full_proof_training_data"\nsrcDir = "ntp"\nsupportInterpreter = true\n' >> "$lf"
    else
      printf '\nlean_lib TrainingData where\n  srcDir := "ntp"\n\nlean_exe full_proof_training_data where\n  root := `scripts.full_proof_training_data\n  srcDir := "ntp"\n  supportInterpreter := true\n' >> "$lf"
    fi
    s1=$(date +%s)
    if timeout 2400 lake build full_proof_training_data >> "$LOG.toolkit.log" 2>&1 && [ -x .lake/build/bin/full_proof_training_data ]; then
      timeout 1800 lake env .lake/build/bin/full_proof_training_data "$mod" > "$OUT/toolkit_fullproof.jsonl" 2>> "$LOG.toolkit.log"
      rc_tk=$?
      tk_lines=$(wc -l < "$OUT/toolkit_fullproof.jsonl")
      tk_s=$(( $(date +%s) - s1 ))
      if [ $rc_tk -eq 0 ] && [ "$tk_lines" -gt 0 ]; then tk_ok=true; tk_commit=$c; break; fi
    fi
  done
  cp "$OUT/lakefile.orig" "$lf"; rm -rf ntp
  echo "{\"module\":\"$mod\",\"rc_module_build\":$rc_mod,\"fallback_rc\":$rc_fb,\"fallback_complete\":$fb_end,\"fallback_theorems_in_module\":$fb_thm_mod,\"fallback_theorems_all\":$fb_thm,\"fallback_s\":$fb_s,\"toolkit_ok\":$tk_ok,\"toolkit_commit\":\"$tk_commit\",\"toolkit_tried\":\"$tk_tried\",\"toolkit_lines\":$tk_lines,\"toolkit_s\":$tk_s,\"extract_total_s\":$(( $(date +%s) - s0 ))}" > "$OUT/extract.json"
  touch "$N4A/done/$name.extract"
fi
python3 - "$OUT" "$name" "$commit" <<'EOF'
import json, sys, os
o = sys.argv[1]
r = {'name': sys.argv[2], 'commit': sys.argv[3]}
for k in ('build', 'extract'):
    p = os.path.join(o, k + '.json')
    if os.path.exists(p):
        r[k] = json.load(open(p))
json.dump(r, open(os.path.join(o, 'result.json'), 'w'), indent=1)
print(json.dumps(r))
EOF

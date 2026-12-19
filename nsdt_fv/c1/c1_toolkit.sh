#!/usr/bin/env bash
# C1: build ntp-toolkit (cmu-l3/ntp-toolkit) against one snapshot's toolchain (pod side).
# The toolkit's own driver (scripts/extract_repos.py) writes a Lake package that requires the target repository, so
# that the toolkit is compiled against the target's toolchain and dependencies (Mathlib, Batteries, Cli come from the
# target). Here the same is done in place: the toolkit's sources (TrainingData/, scripts/*.lean) at a toolkit commit
# chosen by the snapshot's toolchain are copied to <snap>/ntp/ and declared as a lean_lib and lean_exes in the
# snapshot's own lakefile (a copy of the original is kept and restored afterwards), so the snapshot's built
# dependencies are reused. doc-gen4, which the toolkit's lakefile also requires, is not imported by these modes.
# For each mode, toolkit commits are tried in order until 'lake build <mode>' succeeds; the binary is kept in
# <snap>/.ntpbin/<mode> and the outcome goes to $C1/toolkit_builds.csv. A mode with no successful commit is done by
# the Appendix A fallback extractor (c1_extract.py).  Usage: c1_toolkit.sh <snap>...
set -u
C1=${C1:-$HOME/c1}
export PATH=$HOME/.elan/bin:$PATH TMPDIR=$C1/tmp
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; export no_proxy='*' NO_PROXY='*'
TK=$C1/git/ntp-toolkit
[ -d "$TK/.git" ] || git clone -q https://github.com/cmu-l3/ntp-toolkit.git "$TK"
CSV=$C1/toolkit_builds.csv
[ -f "$CSV" ] || echo "snapshot,toolchain,mode,toolkit_commit,toolkit_toolchain,result,seconds" > "$CSV"
MODES="full_proof_training_data training_data premises declarations imports"
commits_for() {
  case "$1" in
    *v4.6.0*) echo "65a2af2 11601ac ca37927" ;;
    *v4.8.0*|*v4.9.0*) echo "11601ac b2bbcfc 96a8ebb ca37927 6776d0c" ;;
    *v4.20.1*|*v4.20.0*) echo "cc78550 80c57b6 22d51a8" ;;
    *v4.21.0*) echo "22d51a8 78214ab cc78550" ;;
    *v4.24.0*) echo "64c9047 f1cbc75 e304d9d 4085329 22d51a8 cc78550" ;;   # older commits: before doc-gen4 became an import of full_proof/training_data
    *v4.26.0*) echo "64c9047 f1cbc75" ;;
    *) echo "64c9047" ;;
  esac
}
inject() {   # $1 = lakefile, $2 = modes; appends a lib and exes with srcDir ntp
  if [ "${1##*.}" = "toml" ]; then
    printf '\n[[lean_lib]]\nname = "TrainingData"\nsrcDir = "ntp"\n' >> "$1"
    for m in $2; do printf '\n[[lean_exe]]\nname = "%s"\nroot = "scripts.%s"\nsrcDir = "ntp"\nsupportInterpreter = true\n' "$m" "$m" >> "$1"; done
  else
    printf '\nlean_lib TrainingData where\n  srcDir := "ntp"\n' >> "$1"
    for m in $2; do printf '\nlean_exe %s where\n  root := `scripts.%s\n  srcDir := "ntp"\n  supportInterpreter := true\n' "$m" "$m" >> "$1"; done
  fi
}
for snap in "$@"; do
  marker=$C1/done/toolkit.$snap
  [ -e "$marker" ] && { echo "skip $snap"; continue; }
  d=$C1/snap/$snap
  [ -e "$C1/done/build.$snap" ] || { echo "$snap not built yet"; continue; }
  tc=$(tr -d '[:space:]' < "$d/lean-toolchain")
  lf=$d/lakefile.lean; [ -f "$lf" ] || lf=$d/lakefile.toml
  [ -f "$lf.c1orig" ] || cp "$lf" "$lf.c1orig"
  mkdir -p "$d/.ntpbin"; log=$C1/logs/toolkit.$snap.log
  for c in $(commits_for "$tc"); do
    need=""; for m in $MODES; do [ -x "$d/.ntpbin/$m" ] || need="$need $m"; done
    [ -z "$need" ] && break
    rm -rf "$d/ntp"; mkdir -p "$d/ntp"
    git -C "$TK" archive "$c" TrainingData TrainingData.lean scripts | tar x -C "$d/ntp"
    have=""; for m in $need; do [ -f "$d/ntp/scripts/$m.lean" ] && have="$have $m"; done
    ttc=$(git -C "$TK" show "$c:lean-toolchain" | tr -d '[:space:]')
    for m in $need; do case " $have " in *" $m "*) ;; *) echo "$snap,$tc,$m,$c,$ttc,absent_in_commit,0" >> "$CSV" ;; esac; done
    [ -z "$have" ] && continue
    cp "$lf.c1orig" "$lf"; inject "$lf" "$have"
    for m in $have; do
      s0=$(date +%s); echo "=== $c $m $(date -u +%FT%TZ)" >> "$log"
      if ( cd "$d" && timeout 3600 lake build "$m" ) >> "$log" 2>&1 && [ -x "$d/.lake/build/bin/$m" ]; then
        cp "$d/.lake/build/bin/$m" "$d/.ntpbin/$m"; echo "$c" > "$d/.ntpbin/$m.commit"; res=ok
      else res=failed; fi
      echo "$snap,$tc,$m,$c,$ttc,$res,$(( $(date +%s) - s0 ))" >> "$CSV"
    done
  done
  cp "$lf.c1orig" "$lf"
  touch "$marker"
done
echo "c1_toolkit finished $(date -u +%FT%TZ)"

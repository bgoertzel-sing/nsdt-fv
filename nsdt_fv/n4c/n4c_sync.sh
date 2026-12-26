#!/usr/bin/env bash
# N4C sync (pop-os, run from the repository root). For every unit finished on the GPU pod and not yet synced:
#   generation unit: tar of run/gens/<unit> -> $N4C_LOCAL/gens/<unit>.tgz, the source's per-file sha256 list checked on
#     the local unpacked copy, then pushed to Ilya's pod ($N4C_DEST/run/gens/<unit>), checked there against the same list,
#     and only then marked done ($N4C_DEST/run/done/gen.<unit>) for the check loop (n4c_checkloop.sh);
#   training unit: tar of run/adapters/order<o>/s<k> -> $N4C_LOCAL/adapters/, checked the same way (adapters stay on pop-os).
# Also copies the small bookkeeping (run/cfg, run/logs, run/unit_times.json, logs/) each time, and when the source has
# run/done/queue and every generation unit is synced, writes $N4C_DEST/run/done/queue. Idempotent (markers in
# $N4C_LOCAL/synced). Source: the rented pod over rpssh.sh, root /workspace/n4c; for the dry run SRC_SSH='bash
# nsdt_fv/c0/jhssh.sh' SRC_ROOT=/home/jovyan/n4c/dry. Destination Ilya's pod root N4C_DEST (default /home/jovyan/n4c).
set -u
L=${N4C_LOCAL:-/home/openclaw/research-agent/projects/nsdt-fv/artifacts/N4C}
SRC=${SRC_SSH:-bash nsdt_fv/n4c/rpssh.sh}; SR=${SRC_ROOT:-/workspace/n4c}
J="bash nsdt_fv/c0/jhssh.sh"; DR=${N4C_DEST:-/home/jovyan/n4c}
ts() { date -u +%FT%TZ; }
mkdir -p $L/gens $L/adapters $L/synced $L/meta $L/tmp
fetch() {  # fetch <source dir relative to SR> <local tgz>: tar + per-file sha256 list, checked locally
  local d=$1 out=$2 tmp
  $SRC "cd $SR/$(dirname $d) && tar czf - $(basename $d)" > $out.part || return 1
  $SRC "cd $SR/$d && find . -type f | sort | xargs sha256sum" > $out.sha256 || return 1
  tmp=$(mktemp -d -p $L/tmp); tar xzf $out.part -C $tmp || { rm -rf $tmp; return 1; }
  ( cd $tmp/$(basename $d) && sha256sum -c --quiet $out.sha256 ) || { echo "$(ts) checksum mismatch $d"; rm -rf $tmp; return 1; }
  rm -rf $tmp; mv $out.part $out
}
done_src=$($SRC "ls $SR/run/done 2>/dev/null") || { echo "$(ts) source unreachable"; exit 1; }
rc=0
for m in $done_src; do
  [ -e $L/synced/$m ] && continue
  case $m in
    gen.*) u=${m#gen.}
      fetch run/gens/$u $L/gens/$u.tgz || { rc=1; continue; }
      $J "mkdir -p $DR/run/gens $DR/run/done $DR/incoming && cat > $DR/incoming/$u.tgz" < $L/gens/$u.tgz || { rc=1; continue; }
      $J "cd $DR/run/gens && rm -rf $u && tar xzf $DR/incoming/$u.tgz && cd $u && sha256sum -c --quiet -" < $L/gens/$u.tgz.sha256 \
        || { echo "$(ts) checksum mismatch on Ilya's pod for $u"; rc=1; continue; }
      $J "touch $DR/run/done/gen.$u" && touch $L/synced/$m && echo "$(ts) synced $u ($(wc -l < $L/gens/$u.tgz.sha256) files)" ;;
    train.*) u=${m#train.}; o=$(echo $u | grep -o 'order[0-9]'); k=$(echo $u | grep -o '__s[0-9]' | tr -d _)
      fetch run/adapters/$o/$k $L/adapters/${o}_$k.tgz || { rc=1; continue; }
      touch $L/synced/$m && echo "$(ts) copied adapter $o/$k ($(wc -l < $L/adapters/${o}_$k.tgz.sha256) files)" ;;
  esac
done
$SRC "cd $SR && tar czf - run/cfg run/logs run/unit_times.json logs 2>/dev/null" > $L/meta/meta.tgz.part && mv $L/meta/meta.tgz.part $L/meta/meta.tgz
if echo "$done_src" | grep -qx queue; then
  left=0; for m in $done_src; do case $m in gen.*) [ -e $L/synced/$m ] || left=1 ;; esac; done
  [ $left -eq 0 ] && $J "touch $DR/run/done/queue"
fi
exit $rc

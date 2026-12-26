#!/usr/bin/env bash
# N4C dry run on Ilya's pod (docs/N_PLAN.md section 7b, step 1): the bundle unpacked into ~/n4c/dry, its checksums checked,
# and the adapted queue (n4c_queue.sh, unchanged) run with Qwen3-1.7B (N4B's venv and model cache) on a few items: the
# first DRY_GEN prompts of gen_order.jsonl.gz and the first DRY_TRAIN records of each training file (prep_dry/). Every
# unit of the queue runs (2 orders x (train, row, train, row), then the base row). Outputs stay on the pod; they are not
# pilot results. Log ~/n4c/dry/logs/queue.driver.log.
set -u
H=$HOME; N=$H/n4c/dry; PY=$H/c2/venv/bin/python
DRY_GEN=${DRY_GEN:-4}; DRY_TRAIN=${DRY_TRAIN:-8}
rm -rf $N; mkdir -p $N/logs $N/done $N/prep_dry
tar xzf $H/n4c/bundle.tgz -C $N && (cd $N && sha256sum -c SHA256SUMS > logs/sums.txt) && touch $N/done/bundle || { echo "bundle check failed"; exit 1; }
echo "dry-run (no amendment: not a pilot run)" > $N/amendment.commit
$PY - "$N" "$DRY_GEN" "$DRY_TRAIN" <<'EOF'
import gzip, sys
N, g, t = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
for name, k in (('gen_order', g), ('train_lean4lean', t), ('train_FLT', t)):
    with gzip.open(f'{N}/prep/{name}.jsonl.gz', 'rt') as f, gzip.open(f'{N}/prep_dry/{name}.jsonl.gz', 'wt') as o:
        for i, l in enumerate(f):
            if i >= k:
                break
            o.write(l)
EOF
N4C=$N N4C_PY=$PY N4C_MODEL=Qwen/Qwen3-1.7B N4C_SLUG=dry-qwen3-1.7b N4C_PREP=$N/prep_dry N4C_HF=$H/c2/hf \
  bash $N/n4c_queue.sh >> $N/logs/queue.driver.log 2>&1
echo "dry run exit $?" >> $N/logs/queue.driver.log

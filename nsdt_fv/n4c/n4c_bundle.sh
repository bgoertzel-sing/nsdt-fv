#!/usr/bin/env bash
# N4C bundle (runs on Ilya's pod; docs/N_PLAN.md section 7b). Collects exactly what N4B's GPU queue used, checked against
# bundle_inputs.sha256 (code: the pod's ~/c3/bin copies, the same blobs as nsdt_fv/c3/c3_gen.py at 7fa034a and
# c3_train.py, c2/c2_lib.py, c2/c2_extract.py at main; the answer cap; N4B's prompts and training files, hashes from
# runs/N4B/pod_outputs.sha256), plus N4C's queue, setup script and the pinned package versions of the pod's venv
# (requirements_n4c.lock = pip freeze of ~/c2/venv). Writes ~/n4c/bundle/ with SHA256SUMS and ~/n4c/bundle.tgz (+ .sha256).
# The bundle holds prompt and training text of the two repositories: it goes to the rented pod only, never to git.
set -eu
H=$HOME; N=$H/n4c; B=$N/bundle
sha256sum -c $N/bin/bundle_inputs.sha256
rm -rf $B $N/bundle.tgz; mkdir -p $B/code $B/prep
cp $H/c3/bin/c3_gen.py $H/c3/bin/c3_train.py $H/c3/bin/c2_lib.py $H/c3/bin/c2_extract.py $B/code/
cp $H/c3/cap.json $B/
cp $H/n4b/prep/gen_order.jsonl.gz $H/n4b/prep/train_lean4lean.jsonl.gz $H/n4b/prep/train_FLT.jsonl.gz $B/prep/
cp $N/bin/n4c_queue.sh $N/bin/n4c_setup.sh $N/bin/requirements_n4c.lock $B/
cd $B && find . -type f ! -name SHA256SUMS | sort | xargs sha256sum > SHA256SUMS && sha256sum -c SHA256SUMS >/dev/null
tar czf $N/bundle.tgz -C $B .
cd $N && sha256sum bundle.tgz > bundle.tgz.sha256
cat $N/bundle.tgz.sha256; sha256sum $B/SHA256SUMS

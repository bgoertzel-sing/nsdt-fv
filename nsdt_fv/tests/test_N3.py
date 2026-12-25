"""N3 tests (order t-2026-12-24-nsdt-fv-n3-forgetting): the estimators of n3_sim.py and the fixed parent splits of
n3_report.py on constructed data, and the shape of the N3 queue (no GPU, no pod)."""
import importlib.util
import math
import re
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1] / 'n3'


def _load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_estimators_identical_rows_give_zero():
    S = _load('n3_sim')
    rng = np.random.default_rng(0)
    N = 40
    stage = np.repeat(np.arange(1, 9), 5)
    k = rng.integers(0, 5, size=(1, 1, 1, N))
    k1 = np.broadcast_to(k, (2, 2, 8, N)).copy()       # every row identical
    folds = rng.random((2, S.M_SPLITS, N)) < 0.5
    e1, e2, e3 = S.F_estimators(k1, k1.copy(), stage, folds)
    assert np.allclose(e1, 0) and np.allclose(e2, 0) and np.allclose(e3, 0)


def test_estimators_detect_total_forgetting():
    S = _load('n3_sim')
    N = 80
    stage = np.repeat(np.arange(1, 9), 10)
    k1 = np.full((1, 1, 8, N), 4)
    k1[..., 7, :] = 0                                    # last row solves nothing
    k1[..., 7, stage == 8] = 4
    folds = np.zeros((1, S.M_SPLITS, N), dtype=bool)
    for j in range(1, 9):
        idx = np.where(stage == j)[0]
        folds[:, :, idx[:5]] = True
    e1, e2, e3 = S.F_estimators(k1, k1.copy(), stage, folds)
    assert np.allclose(e1, 1) and np.allclose(e2, 1) and np.allclose(e3, 1)


def test_unbiased_pass4():
    comb = [1 - math.comb(8 - c, 4) / math.comb(8, 4) for c in range(9)]
    assert comb[0] == 0 and comb[8] == 1 and abs(comb[1] - 0.5) < 1e-12


def test_report_folds_fixed_halves():
    R = _load('n3_report')
    info = {f'a{i}': {'parent': f'p{i // 2}'} for i in range(20)}
    ids = {1: sorted(info)}
    f1 = R.fold_masks(ids, info)
    f2 = R.fold_masks(ids, info)
    assert (f1[1] == f2[1]).all() and f1[1].shape == (R.M_SPLITS, 20)
    for row in f1[1]:
        par_a = {info[i]['parent'] for i, x in zip(ids[1], row) if x}
        assert len(par_a) == 5                                   # half of the 10 parents
        for i, x in zip(ids[1], row):                            # a parent's items stay together
            assert x == (info[i]['parent'] in par_a)


def test_queue_rows_and_seeds():
    q = (HERE / 'n3_queue.sh').read_text()
    assert 'for s in 1 2; do' in q and 'seq 1 $T' in q and 'T=8' in q
    assert "'seed': int(seed)" in q and '$((100 * s + t))' in q
    assert "'enable_thinking': False" in q and "'n': 8" in q
    assert re.search(r"'r': 32, 'alpha': 64", q)

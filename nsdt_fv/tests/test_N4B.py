"""N4B tests: window members match step A's counts; the report recovers planted gains (known-answer canary for the
report path, synthetic outcomes, no model output)."""
import gzip
import json
import math

from nsdt_fv.n4b import n4b_members, n4b_report as R


def test_members_match_step_a():
    for repo, (n, w, t) in {'lean4lean': (352, 282, 70), 'FLT': (423, 338, 85)}.items():
        m = n4b_members.members(repo)
        assert (m['n_new'], m['n_wake'], m['n_test']) == (n, w, t)
        assert m['step_a_shared_keys_total'] == 0
        assert len({x['name_sha16'] for x in m['members']}) == n
        test_dates = [x['entry_date'] for x in m['members'] if x['split'] == 'test']
        wake_dates = [x['entry_date'] for x in m['members'] if x['split'] == 'wake']
        assert min(test_dates) >= max(wake_dates)          # plan 5.2: the last 20% by entry date are test


def _pod(tmp_path, planted):
    """planted[(row, stage)] = solved samples per item (same for every gate item)"""
    items, rows = [], []
    pos = 0
    for st in (R.L, R.F):
        for i in range(40):
            h = f'{st[:2]}{i:014d}'
            items.append({'h': h, 'stage': st, 'set': 'gate' if i < 36 else 'trivial', 'gt': 'strict', 'gen_pos': pos})
            pos += 1
            for key, u in R.U.items():
                c = planted[(key, st)] if i < 36 else 8
                for k in range(8):
                    ok = k < c
                    rows.append({'unit': u, 'h': h, 'k': k, 'finish': 'stop', 'n_tokens': 10, 'extract': 'ok',
                                 'cand': 'c1' if ok else ('c2' if k % 2 else None), 'result': 'pass' if ok else 'fail',
                                 'sorry': False, 'axioms': ['propext'] if ok else None})
    pod = tmp_path / 'pod'
    pod.mkdir()
    (pod / 'sets_public.json').write_text(json.dumps({'items': items, 'n_train': {R.L: 100, R.F: 120}}))
    with gzip.open(pod / 'outcomes.jsonl.gz', 'wt') as f:
        f.write(''.join(json.dumps(r) + '\n' for r in rows))
    ut = {u: {'minutes': 10.0} for u in R.U.values()}
    for o, a, b in ((1, 'lean4lean', 'FLT'), (2, 'FLT', 'lean4lean')):
        ut[f'{R.S}__order{o}__s1-{a}__train'] = {'minutes': 5.0}
        ut[f'{R.S}__order{o}__s2-{b}__train'] = {'minutes': 5.0}
    (pod / 'unit_times.json').write_text(json.dumps(ut))
    return pod


def test_report_recovers_planted_gain(tmp_path, monkeypatch):
    p = {(k, st): 0 for k in R.U for st in (R.L, R.F)}
    p[('o1r1', R.F)], p[('o1r2', R.F)] = 1, 4          # FLT second-stage gain: pass@4 c=4 minus c=1
    p[('o2r1', R.L)], p[('o2r2', R.L)] = 0, 2          # lean4lean second-stage gain
    pod = _pod(tmp_path, p)
    out = tmp_path / 'out'
    monkeypatch.setattr('sys.argv', ['x', '--pod', str(pod), '--out', str(out), '--reps', '200', '--sim-reps', '0'])
    R.main()
    res = json.loads((out / 'report.json').read_text())
    pa = lambda c: 1 - math.comb(8 - c, 4) / math.comb(8, 4)
    gF, gL = 100 * (pa(4) - pa(1)), 100 * (pa(2) - pa(0))
    m = res['main_second_stage_gain_pass4']
    vals = list(m.values())
    assert abs(vals[0][0] - round(gF, 2)) < 0.02 and abs(vals[1][0] - round(gL, 2)) < 0.02
    assert abs(m['mean'][0] - round((gF + gL) / 2, 2)) < 0.02
    assert vals[0][1][0] == vals[0][1][1]                     # identical items: zero-width interval
    assert res['reading'] == ('enough' if (gF + gL) / 2 > 10 else 'too little')
    assert res['trivial_pass4']['base'][R.L] == 100.0


def _walk_axioms(o, out):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ('axioms', 'gt_axioms') and isinstance(v, list):
                out.extend(v)
            else:
                _walk_axioms(v, out)
    elif isinstance(o, list):
        for v in o:
            _walk_axioms(v, out)


def test_canary_pub_hashes_axiom_names(tmp_path):
    from nsdt_fv.n4b import n4b_collect_pod as C
    raw = {'gt_counts': {}, 'gt_not_strict': [{'id_h16': 'x', 'axioms': ['propext', 'sorryAx', 'Foo.bar_eq']},
                                              {'id_h16': 'y', 'axioms': None}]}
    pub = C.canary_pub(raw)
    ax = pub['gt_not_strict'][0]['axioms']
    assert 'sorryAx' not in ax and 'Foo.bar_eq' not in ax and 'propext' in ax
    assert 'ax:' + C.h16('sorryAx') in ax and pub['gt_not_strict'][1]['axioms'] is None
    assert C.canary_pub(pub) == pub                                   # idempotent
    assert raw['gt_not_strict'][0]['axioms'] == ['propext', 'sorryAx', 'Foo.bar_eq']   # input untouched


def test_committed_n4b_files_have_no_raw_axiom_names():
    """review 1: every axiom list committed under runs/N4B holds standard axioms or hashes only; the pod copy of the
    canary equals the pre-run copy"""
    from pathlib import Path
    run = Path(R.PKG) / 'runs' / 'N4B'
    seen = 0
    for p in sorted(run.rglob('*.json')) + [run / 'pod' / 'outcomes.jsonl.gz']:
        if p.suffix == '.gz':
            objs = [json.loads(l) for l in gzip.open(p, 'rt')]
        else:
            objs = [json.loads(p.read_text())]
        ax = []
        _walk_axioms(objs, ax)
        seen += len(ax)
        bad = sorted({a for a in ax if a not in R.STD and not a.startswith('ax:')})
        assert not bad, (str(p), bad[:5])
    assert seen > 0
    assert (run / 'pod' / 'canary.json').read_bytes() == (run / 'pre' / 'canary.json').read_bytes()

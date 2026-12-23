#!/usr/bin/env python3
"""C3 crash sensitivity (report check): recompute LA/ACC/F and the F bootstrap with every repl_crash/prefix_crash/prefix_timeout/timeout row counted as pass instead of non-pass. Run on the pod: cd ~/c3/bin && ~/c2/venv/bin/python c3_sensitivity.py"""
import sys, json, os
sys.argv=['x']
sys.path.insert(0, os.path.expanduser('~/c3/bin'))
import c3_report as C
import c3_lib as L3
from collections import Counter
BAD={'repl_crash','prefix_crash','prefix_timeout','timeout'}
orig=C.rows_of
def flip(u):
    rs=orig(u)
    return {k:(dict(r,result='pass',sorry=False) if r.get('result') in BAD else r) for k,r in rs.items()}
es=json.loads((C.R/'prep'/'eval_sets.json').read_text()); stages=es['stages']; T=len(stages)
tbi={i: es['test_by_stage'][s] for i,s in enumerate(stages,1)}
out={}
for label,fn in (('as_run',orig),('all_crash_pass',flip)):
    C.rows_of=fn
    data={}
    for arm in C.ARMS:
        for mode in C.MODES:
            per_t={}
            aff=Counter()
            for t in range(0,T+1):
                u=C.uname(arm,t,mode)
                if u not in data: data[u]=C.unit_data(u)
                per_t[t]=data[u][0]
            a8=L3.matrix(per_t,tbi,8); a4=L3.matrix(per_t,tbi,4); m=L3.metrics(a8,a4,T)
            lo,hi=L3.bootstrap_F(per_t,tbi,T,n=2000,seed=0)
            out[f'{label}|{arm}|{mode}']={'F':m['F'],'ci':[lo,hi],'LA':m.get('LA'),'ACC':m.get('ACC')}
# affected obligations per unit
C.rows_of=orig
aff={}
for arm in C.ARMS:
  for mode in C.MODES:
    for t in range(0,T+1):
      u=C.uname(arm,t,mode); rs=orig(u)
      ids=set(r['job'].split('|')[1] for r in rs.values() if r.get('result') in BAD)
      if ids: aff[u]=len(ids)
out['affected_obligations_per_unit']=aff
print(json.dumps(out,indent=1))


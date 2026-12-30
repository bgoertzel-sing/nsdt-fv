"""N3 pass@8 cells per gate item, bootstrap SEs of N3's arm differences (dream-ahead design, section 5).
Run from any folder: python nsdt_fv/d1/power/n3_cells.py. Reads only runs/N2/sets.json and runs/N3/outcomes.jsonl.gz."""
import json,gzip,collections,sys
from pathlib import Path
import numpy as np
R=str(Path(__file__).resolve().parents[2]/'runs')+'/'
S=json.load(open(R+'N2/sets.json')); st=S['stages']; sets=S['sets']
item={}
for k in('test_whole','test_finer'):
    for j,s in enumerate(st,1):
        for i in sets[k]['ids'].get(s,[]): item[i]=(j,i.split('#')[0],k)
OK={'propext','Classical.choice','Quot.sound'}
cnt=collections.defaultdict(lambda:[0]*8); res=collections.Counter(); cs=[]; seen=set()
for l in gzip.open(R+'N3/outcomes.jsonl.gz','rt'):
    d=json.loads(l); res[d['result']]+=1
    if d.get('check_s') is not None and (d['unit'],d['id'],d['cand']) not in seen:
        seen.add((d['unit'],d['id'],d['cand'])); cs.append(d['check_s'])
    if d['id'] in item:
        ok=d['result'] in('ok','pass') and not d.get('sorry') and d.get('axioms') is not None and set(d['axioms'])<=OK
        cnt[d['unit'],d['id']][d['k']]=int(ok)
print('results',res); print('distinct checks',len(cs),'mean s',np.mean(cs),'sum h',sum(cs)/3600)
ids=sorted(item); J=np.array([item[i][0] for i in ids]); par=[item[i][1] for i in ids]
P={p:n for n,p in enumerate(sorted(set(par)))}; pi=np.array([P[p] for p in par])
def row(u): return np.array([cnt[u,i] if (u,i) in cnt else [np.nan]*8 for i in ids],float)
def u(s,t): return f'qwen3-1.7b__B2-seed{s}__s{t:02d}' if t else 'qwen3-1.7b__base__s00'
rows={(s,t):row(u(s,t)) for s in(1,2) for t in range(9)}
def cell(s,off): return np.array([rows[s,J[n]+off][n] for n in range(len(ids))]).max(1)
base=rows[1,0].max(1)
A={('prev',s):cell(s,-1) for s in(1,2)}; A.update({('after',s):cell(s,0) for s in(1,2)})
print('stage n  base prev after (pass@8, 2-seed mean)')
for j in range(1,9):
    m=J==j; print(j,st[j-1],m.sum(),*[round(100*x[m].mean(),1) for x in(base,(A['prev',1]+A['prev',2])/2,(A['after',1]+A['after',2])/2)])
rng=np.random.default_rng(20261229); np_=len(P); pst=np.zeros(np_,int); pst[pi]=J
def boot(d,name,drop=None):
    m=np.ones(len(d),bool) if drop is None else ~np.isin(J,drop)
    s=np.bincount(pi[m],d[m],np_); n=np.bincount(pi[m],minlength=np_).astype(float); pool=[];avg=[]
    G=[np.where((pst==j)&(n>0))[0] for j in range(1,9)]; G=[g for g in G if len(g)]
    for _ in range(4000):
        a=b=0; q=[]
        for g in G:
            c=rng.choice(g,len(g)); x,y=s[c].sum(),n[c].sum(); a+=x;b+=y;q.append(x/y)
        pool.append(a/b);avg.append(np.mean(q))
    pt=np.mean([d[m&(J==j)].mean() for j in range(1,9) if (m&(J==j)).any()])
    print(f'{name:34s} n={m.sum()} pooled {100*d[m].mean():.1f} SE {100*np.std(pool):.2f} | stage avg {100*pt:.1f} SE {100*np.std(avg):.2f} | up {(d[m]>0).mean():.3f} down {(d[m]<0).mean():.3f}')
for drop,l in((None,'all'),([7],'no iris@w2')):
    boot((A['prev',1]+A['prev',2])/2-base,'prev-base '+l,drop)
    boot((A['after',1]+A['after',2])/2-(A['prev',1]+A['prev',2])/2,'after-prev, 2 seeds '+l,drop)
    boot(A['after',1]-A['prev',1],'after-prev seed1 '+l,drop); boot(A['after',2]-A['prev',2],'after-prev seed2 '+l,drop)
    boot(A['prev',1]-A['prev',2],'NULL prev s1-s2 '+l,drop); boot(A['after',1]-A['after',2],'NULL after s1-s2 '+l,drop)

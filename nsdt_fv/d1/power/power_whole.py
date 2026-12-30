# Reproduces the design's power figures: `python nsdt_fv/d1/power/power_whole.py`; the 0.90 is "power half" on the line
# `whole` (dream training worth half of human training, 2 seeds, whole theorems, clusters = parent theorems).
# Power for "dream arm vs control", built from N3's real pass@8 cells. Truth: with prob f an item (by parent proof)
# behaves as after human training, else as the previous-stage model.
from pathlib import Path
__file__=str(Path(__file__).resolve())
exec(Path(__file__).with_name('n3_cells.py').read_text().split('rng=np.random')[0])
rng=np.random.default_rng(20261230); NP=len(P); pst=np.zeros(NP,int); pst[pi]=J
def run(stages,f,seeds,sims=300,B=400,ref='prev'):
    m=np.isin(J,stages); G=[np.where(pst==j)[0] for j in stages]; hit=0; est=[]
    for _ in range(sims):
        d=np.zeros(len(ids))
        for r in range(seeds):
            a,b=rng.permutation([1,2]); take=(rng.random(NP)<f)[pi]
            dr=np.where(take,A['after',a],A['prev',a]); d+=(dr-(A['prev',b] if ref=='prev' else base))/seeds
        # resample parents once to make a new "world", then bootstrap the CI in that world
        s=np.bincount(pi[m],d[m],NP); n=np.bincount(pi[m],minlength=NP).astype(float)
        w=np.concatenate([rng.choice(g,len(g)) for g in G]); st0=pst[w]; x,y=s[w],n[w]
        W=np.concatenate([rng.multinomial(k,[1/k]*k,size=B) for k in [(st0==j).sum() for j in stages]],axis=1)
        q=(W@x)/(W@y); lo=np.percentile(q,2.5); hit+=lo>0; est.append(x.sum()/y.sum())
    return hit/sims,100*np.mean(est),100*np.std(est)

import json,gzip
man={}
for l in gzip.open(R+'C1/stream_manifest.jsonl.gz','rt'):
    d=json.loads(l); man[d['id']]=d['module']
mod=np.array([man.get(str(i).split('#')[0],'?') for i in ids]); print('unmatched modules',(mod=='?').sum())
g=(A['after',1]+A['after',2]-A['prev',1]-A['prev',2])/2

whole=np.array(['#' not in str(i) for i in ids])
def runm(m,f,sims=300,B=400):
    sg=sorted(set(J[m])); G=[np.unique(pi[m&(J==j)]) for j in sg]; hit=0; est=[]; n=np.bincount(pi[m],minlength=NP).astype(float)
    for _ in range(sims):
        d=np.zeros(len(ids))
        for r in range(2):
            a,b=rng.permutation([1,2]); take=(rng.random(NP)<f)[pi]; d+=(np.where(take,A['after',a],A['prev',a])-A['prev',b])/2
        s=np.bincount(pi[m],d[m],NP); w=[rng.choice(x,len(x)) for x in G]
        num=den=0
        for x in w:
            W=rng.multinomial(len(x),[1/len(x)]*len(x),size=B); num=num+W@s[x]; den=den+W@n[x]
        hit+=np.percentile(num/den,2.5)>0; c=np.concatenate(w); est.append(s[c].sum()/n[c].sum())
    return hit/sims,100*np.mean(est)
six=np.isin(J,[2,3,4,5,6,8])
for lab,m in(('all',six),('whole',six&whole),('finer',six&~whole),('whole no iris',six&whole&(J!=3))):
    out=[]
    for lb in(pi.astype(str),mod):
        k=sorted({(int(a),b) for a,b in zip(J[m],lb[m])}); ix={c:i for i,c in enumerate(k)}; z=np.array([ix[(int(a),b)] for a,b in zip(J[m],lb[m])])
        S=np.bincount(z,g[m],len(k)); n=np.bincount(z); sj=np.array([a for a,_ in k])
        W=np.concatenate([rng.multinomial((sj==j).sum(),[1/(sj==j).sum()]*(sj==j).sum(),size=4000) for j in sorted(set(J[m]))],axis=1); q=100*(W@S)/(W@n)
        out.append('%d clusters SE %.2f CI %.1f..%.1f'%(len(k),q.std(),*np.percentile(q,[2.5,97.5])))
    print(lab,m.sum(),'gain %.2f'%(100*g[m].mean()),out,'power half %.2f full %.2f'%(runm(m,.5)[0],runm(m,1)[0]),flush=True)

import json,collections
def load(p):
    d={}
    for l in open(p):
        if l.strip():
            r=json.loads(l); d[r['job']]=r
    return d
A=load('/home/jovyan/d1s0/recover/step0_check_rows.partial_1550.jsonl')
B=load('/home/jovyan/d1s0/recover/step0_check_rows.partial_2309.jsonl')
C=load('/home/jovyan/d1s0/step0/check/rows.jsonl')
for n,X in (('1550',A),('2309',B),('now',C)):
    print(n,len(X),dict(collections.Counter(r['result'] for r in X.values())))
for n,X in (('1550',A),('2309',B)):
    com=set(X)&set(C); diff=collections.Counter((X[j]['result'],C[j]['result']) for j in com if X[j]['result']!=C[j]['result'])
    print('common with now',n,len(com),'differ',sum(diff.values()),dict(diff))
cr=[r for r in C.values() if r['result']=='repl_crash']
print('crash snaps',dict(collections.Counter(r['snapshot'] for r in cr)))
print('crash in 1550 by snap',dict(collections.Counter(r['snapshot'] for r in A.values() if r['result']=='repl_crash')))

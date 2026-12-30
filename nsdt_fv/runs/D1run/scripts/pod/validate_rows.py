import json,collections
p='/home/jovyan/d1s0/step0/check/rows.jsonl'
b=open(p,'rb').read(); print('bytes',len(b),'ends_nl',b.endswith(b'\n'))
ls=b.decode().splitlines(); bad=0; jobs=collections.Counter(); res=collections.Counter()
for l in ls:
    try: r=json.loads(l); jobs[r['job']]+=1; res[r['result']]+=1
    except Exception: bad+=1
print('lines',len(ls),'bad',bad,'dups',sum(1 for k,v in jobs.items() if v>1)); print(dict(res))

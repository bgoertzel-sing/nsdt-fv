#!/usr/bin/env python3
"""Print the hub's last_activity for this server. Token taken from env or from the
single-user server process environment; never printed."""
import os,json,urllib.request,datetime,glob
def token():
    t=os.environ.get('JUPYTERHUB_API_TOKEN') or os.environ.get('JPY_API_TOKEN')
    if t: return t
    for p in glob.glob('/proc/[0-9]*/environ'):
        try: env=open(p,'rb').read().split(b'\0')
        except Exception: continue
        for kv in env:
            if kv.startswith(b'JUPYTERHUB_API_TOKEN='): return kv.split(b'=',1)[1].decode()
    raise SystemExit('no token found')
def get():
    u=os.environ.get('JUPYTERHUB_API_URL','http://hub:8081/hub/api').rstrip('/')+'/users/'+os.environ.get('JUPYTERHUB_USER','asuarez')
    r=urllib.request.Request(u,headers={'Authorization':'token '+token()})
    d=json.load(urllib.request.urlopen(r,timeout=20))
    sn=os.environ.get('JUPYTERHUB_SERVER_NAME','protohive_nsdt-fv')
    s=(d.get('servers') or {}).get(sn,{})
    return d.get('last_activity'), s.get('last_activity')
if __name__=='__main__':
    ua,sa=get()
    print(datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),'user.last_activity',ua,'server.last_activity',sa,flush=True)

#!/usr/bin/env python3
"""C0 keep-alive method (b), pod side: one authenticated request to the pod's own Jupyter server API that the
server counts as activity (GET api/contents, without no_track_activity), then GET api/status to read the server's
own last_activity. The single-user server forwards its activity to the hub (JUPYTERHUB_ACTIVITY_URL).
The token comes from the environment or the single-user server's process environment and is never printed."""
import datetime, glob, json, os, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from last_activity import token, get  # noqa: E402

BASE = os.environ.get('JUPYTERHUB_SERVICE_PREFIX', '/user/asuarez/protohive_nsdt-fv/')
URL = 'http://127.0.0.1:8888' + BASE


def req(path):
    r = urllib.request.Request(URL + path, headers={'Authorization': 'token ' + token()})
    with urllib.request.urlopen(r, timeout=20) as f:
        return f.status, json.load(f)


def main():
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        c, _ = req('api/contents?content=0')
    except Exception as e:  # report the HTTP error class/code only
        c = getattr(e, 'code', type(e).__name__)
    try:
        s, st = req('api/status')
        srv = st.get('last_activity')
    except Exception as e:
        s, srv = getattr(e, 'code', type(e).__name__), None
    ua, _ = get()
    print(now, 'contents', c, 'status', s, 'jupyter.last_activity', srv, 'hub.user.last_activity', ua, flush=True)


if __name__ == '__main__':
    main()

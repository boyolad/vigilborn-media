#!/usr/bin/env python3
"""Post due Instagram items for Vigil Born via Meta's Instagram API.

  python3 tools/ig_post.py check            # token test, no posting
  python3 tools/ig_post.py due [--dry]      # post everything in schedule.json that is due and not in posted.json
  python3 tools/ig_post.py one <id>         # post one schedule entry now

Reads IG_ACCESS_TOKEN from the environment. Never prints the token.
"""
import json, os, sys, time, datetime, urllib.request, urllib.parse, urllib.error
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IG_USER = '17841480839610989'
BASE_URL = os.environ.get('MEDIA_BASE', 'https://boyolad.github.io/vigilborn-media/')
TOKEN = os.environ.get('IG_ACCESS_TOKEN', '').strip()
API = 'https://graph.instagram.com/v23.0' if TOKEN.startswith('IG') else 'https://graph.facebook.com/v23.0'
ET = ZoneInfo('America/New_York')

def call(method, path, **params):
    params['access_token'] = TOKEN
    data = urllib.parse.urlencode(params).encode()
    url = f'{API}/{path}'
    req = urllib.request.Request(url + ('?' + data.decode() if method == 'GET' else ''),
                                 data=None if method == 'GET' else data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors='replace').replace(TOKEN, '***')
        raise SystemExit(f'API error {e.code} on {path}: {body[:600]}')

def wait_ready(cid, tries=60):
    for _ in range(tries):
        s = call('GET', cid, fields='status_code,status').get('status_code')
        if s == 'FINISHED': return
        if s in ('ERROR', 'EXPIRED'): raise SystemExit(f'container {cid} {s}')
        time.sleep(10)
    raise SystemExit(f'container {cid} not ready in time')

def url(f): return BASE_URL + f

def container(item):
    kind, cap = item['type'], item.get('caption', '')
    files = item['files']
    if kind == 'post':
        return call('POST', f'{IG_USER}/media', image_url=url(files[0]), caption=cap)['id']
    if kind == 'carousel':
        kids = [call('POST', f'{IG_USER}/media', image_url=url(f), is_carousel_item='true')['id'] for f in files]
        return call('POST', f'{IG_USER}/media', media_type='CAROUSEL', children=','.join(kids), caption=cap)['id']
    if kind == 'reel':
        return call('POST', f'{IG_USER}/media', media_type='REELS', video_url=url(files[0]), caption=cap, share_to_feed='true')['id']
    if kind == 'story':
        if files[0].endswith('.mp4'):   # a video Story (vertical clip, up to 60 s)
            return call('POST', f'{IG_USER}/media', media_type='STORIES', video_url=url(files[0]))['id']
        return call('POST', f'{IG_USER}/media', media_type='STORIES', image_url=url(files[0]))['id']
    raise SystemExit(f'unknown type {kind}')

def publish(item):
    cid = container(item)
    wait_ready(cid)
    mid = call('POST', f'{IG_USER}/media_publish', creation_id=cid)['id']
    link = call('GET', mid, fields='permalink').get('permalink', '')
    return mid, link

def load(p, d):
    p = os.path.join(ROOT, p)
    return json.load(open(p)) if os.path.exists(p) else d

def main():
    if not TOKEN: raise SystemExit('IG_ACCESS_TOKEN is not set')
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'check'
    if cmd == 'check':
        me = call('GET', IG_USER, fields='username,media_count,followers_count')
        print('OK', json.dumps(me)); return
    sched = load('schedule.json', [])
    posted = load('posted.json', {})
    now = datetime.datetime.now(ET)
    if cmd == 'one':
        todo = [i for i in sched if i['id'] == sys.argv[2]]
    else:
        todo = [i for i in sched if i['id'] not in posted
                and datetime.datetime.fromisoformat(i['at']).replace(tzinfo=ET) <= now]
    if cmd != 'one' and todo:
        # Dedupe against what is already on Instagram (fresh sessions may not have posted.json).
        live = call('GET', f'{IG_USER}/media', fields='caption,timestamp', limit='50').get('data', [])
        heads = {(m.get('caption') or '').split('\n')[0].strip() for m in live}
        stories = call('GET', f'{IG_USER}/stories', fields='timestamp').get('data', [])
        st_times = [datetime.datetime.fromisoformat(x['timestamp'].replace('+0000', '+00:00')) for x in stories]
        def done(i):
            if i['type'] == 'story':
                at = datetime.datetime.fromisoformat(i['at']).replace(tzinfo=ET)
                return any(t >= at for t in st_times)
            return i['caption'].split('\n')[0].strip() in heads
        todo = [i for i in todo if not done(i)]
    for item in todo:
        if '--dry' in sys.argv: print('WOULD POST', item['id'], item['type'], item['files']); continue
        mid, link = publish(item)
        posted[item['id']] = {'media_id': mid, 'permalink': link, 'at': now.isoformat(timespec='minutes')}
        json.dump(posted, open(os.path.join(ROOT, 'posted.json'), 'w'), indent=1)
        print('POSTED', item['id'], link)
        time.sleep(20)
    if not todo: print('nothing due')

if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Check sources and R2 before a sync run. Always exits 0; writes preflight.json."""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.sources import get_source, PROXY  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (compatible; weishang-store-preflight)'


def http_json(url, headers=None, timeout=40):
    req = urllib.request.Request(url, headers={'User-Agent': UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r), r.status


def check_muzi(src):
    import requests
    store = 'https://a202509022200501892002695.wgstores.com'
    s = requests.Session()
    s.headers.update({'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9'})
    s.get(f'{store}/weshop/store/A202509022200501892002695', timeout=30)
    album = src.get('storeAlbum') or src['album']
    j = s.get(f'{store}/commodity/tags?albumId={album}&transLang=zh&hasVideo=0&hideUnCategorized=true',
              timeout=30).json()
    tags = ((j.get('result') or {}).get('allTags')) or []
    return {'ok': j.get('errcode', 0) in (0, '0', None) and bool(tags),
            'errcode': j.get('errcode'), 'tags': len(tags)}


def check_proxy(src):
    album = urllib.parse.quote(src['album'])
    j, status = http_json(f'{PROXY}?album={album}&op=tags')
    tags = ((j.get('result') or {}).get('allTags')) or []
    ok = status == 200 and j.get('errcode', 0) in (0, '0', None) and bool(tags)
    if ok:
        j2, _ = http_json(f'{PROXY}?album={album}&op=items&ts=-1')
        items = ((j2.get('result') or {}).get('items')) or []
        ok = j2.get('errcode', 0) in (0, '0', None) and bool(items)
    return {'ok': ok, 'status': status, 'errcode': j.get('errcode'), 'tags': len(tags)}


def check_r2(run_id):
    try:
        from lib import r2
        key = f'meta/probes/{run_id}.json'
        r2.put_json_gz(key, {'runId': run_id})
        ok = r2.exists(key)
        return {'ok': bool(ok), 'bucket': os.environ.get('R2_BUCKET')}
    except Exception as e:  # noqa: BLE001
        return {'ok': False, 'error': str(e)[:200]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-id', default=os.environ.get('GITHUB_RUN_ID', 'local'))
    ap.add_argument('--sources', default='muzi,taizi,belts')
    ap.add_argument('--json-out', default='.work/preflight.json')
    args = ap.parse_args()

    out = {'runId': args.run_id, 'sources': {}, 'r2': check_r2(args.run_id)}
    for sid in [x.strip() for x in args.sources.split(',') if x.strip()]:
        src = get_source(sid)
        try:
            out['sources'][sid] = check_muzi(src) if src['mode'] == 'public' else check_proxy(src)
        except Exception as e:  # noqa: BLE001
            out['sources'][sid] = {'ok': False, 'error': str(e)[:200]}
    os.makedirs(os.path.dirname(args.json_out), exist_ok=True)
    json.dump(out, open(args.json_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for k, v in out['sources'].items():
        print(f"PREFLIGHT {k} ok={v.get('ok')} {v}")
    print(f"PREFLIGHT r2 ok={out['r2'].get('ok')}")
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Fetch one source in full, with paging validation, resume and R2 snapshots.

Exit codes: 0 ok, 3 upstream/errcode failure, 4 fetched below --min-ratio.
"""
import argparse
import gzip
import json
import os
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.sources import get_source, PROXY  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126 Safari/537.36')


def _session(src):
    """Requests session with a szwego guest token (muzi public store)."""
    import requests
    store = 'https://a202509022200501892002695.wgstores.com'
    s = requests.Session()
    s.headers.update({'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9'})
    s.get(f'{store}/weshop/store/A202509022200501892002695', timeout=30)
    if 'token' not in s.cookies:
        raise RuntimeError('guest token cookie not set')
    return s


def _check(j, where):
    code = j.get('errcode', 0)
    if code not in (0, '0', None):
        raise RuntimeError(f'{where}: errcode={code} errmsg={j.get("errmsg") or j.get("errmsg") or ""}')
    if 'result' not in j:
        raise RuntimeError(f'{where}: no result in response')
    return j['result']


def fetch_muzi(src, args, state):
    import requests
    store = 'https://a202509022200501892002695.wgstores.com'
    album = src.get('storeAlbum') or src['album']
    s = _session(src)
    tags = s.get(f'{store}/commodity/tags?albumId={album}&transLang=zh&hasVideo=0&hideUnCategorized=true',
                 timeout=30).json()
    tag_list = _check(tags, 'tags')['allTags']
    items, seen = {}, set()
    if args.resume:
        for it in _load_partial(src, args):
            items[it['id']] = it
            seen.add(it['id'])
    cursors = state.get('cursors') or {}
    done = set(state.get('done') or [])
    for idx, t in enumerate(tag_list):
        tid = t['tagId']
        if tid in done:
            continue
        ts = cursors.get(str(tid), '')
        pages = 0
        while pages < args.max_pages_per_tag:
            url = (f'{store}/album/personal/all?searchValue=&searchImg=&startDate=&endDate='
                   f'&transLang=zh&requestDataType=&slipType=0&timestamp={ts}'
                   f'&tagUnion=false&albumId={album}&auditPassword=')
            j = s.post(url, data={'tagList': json.dumps([tid])},
                       headers={'Content-Type': 'application/x-www-form-urlencoded'},
                       timeout=args.timeout).json()
            res = _check(j, f'items tag={tid}')
            page = res.get('items') or []
            fresh = 0
            for it in page:
                gid = it.get('goods_id')
                if not gid:
                    continue
                rec = items.get(gid)
                if rec is None:
                    items[gid] = {
                        'id': gid,
                        'title': (it.get('title') or '').replace('\n', ' ').strip(),
                        'imgs': it.get('imgs') or it.get('imgsSrc') or [],
                        'ts': it.get('time_stamp') or it.get('update_time') or 0,
                        'tagId': tid,
                        'tagIds': [tid],
                    }
                    fresh += 1
                elif tid not in rec.get('tagIds', []):
                    rec.setdefault('tagIds', [rec.get('tagId')]).append(tid)
                    fresh += 1
            pages += 1
            pg = res.get('pagination') or {}
            nxt = pg.get('pageTimestamp')
            if not pg.get('isLoadMore') or not fresh or not nxt or nxt == ts:
                break
            ts = nxt
            if pages % 20 == 0 and args.upload:
                cursors[str(tid)] = ts
                state.update({'cursors': cursors, 'done': sorted(done), 'tagIndex': idx,
                              'fetched': len(items), 'updatedAt': int(time.time())})
                _save_state(src, args, state, items)
            time.sleep(args.sleep)
        cursors[str(tid)] = ''
        done.add(tid)
        state.update({'cursors': cursors, 'done': sorted(done), 'tagIndex': idx,
                      'fetched': len(items), 'updatedAt': int(time.time())})
        print(f'  tag {idx + 1}/{len(tag_list)} {t.get("tagName")} '
              f'fetched={len(items)} pages={pages}', flush=True)
        if args.upload:
            _save_state(src, args, state, items)
    return items, tag_list


def proxy_tags(src, args):
    import requests
    proxy = args.proxy_url or src.get('proxy') or PROXY
    try:
        r = requests.get(f'{proxy}?album={src["album"]}&op=tags', timeout=args.timeout)
        j = r.json()
        res = j.get('result') or {}
        all_tags = res.get('allTags') or []
        gmap = {}
        for g in res.get('tagGroups') or []:
            gname = g.get('tagName') or g.get('name') or ''
            for t in g.get('tags') or []:
                tid = t.get('tagId') if isinstance(t, dict) else t
                if tid:
                    gmap[tid] = gname
        out = []
        for t in all_tags:
            tid = t.get('tagId')
            out.append({'tagId': tid, 'tagName': t.get('tagName') or '',
                        'itemCount': t.get('itemCount') or 0, 'group': gmap.get(tid, '')})
        return out
    except Exception as e:  # noqa: BLE001
        print(f'  tags unavailable: {e}', flush=True)
        return []


def fetch_proxy_tags(src, args, state):
    """Per-tag fetch for proxy albums whose tags identify each product."""
    import requests
    proxy = args.proxy_url or src.get('proxy') or PROXY
    album = src['album']
    s = requests.Session()
    s.headers.update({'User-Agent': UA})
    tags = proxy_tags(src, args)
    items, seen = {}, set()
    if args.resume:
        for it in _load_partial(src, args):
            items[it['id']] = it
            seen.add(it['id'])
    cursors = state.get('cursors') or {}
    done = set(state.get('done') or [])
    for idx, t in enumerate(tags):
        tid = t['tagId']
        if tid in done:
            continue
        ts = cursors.get(str(tid), '')
        pages = 0
        while pages < args.max_pages_per_tag:
            u = (f'{proxy}?album={album}&op=tag_items&tag={tid}'
                 f'&ts={urllib.parse.quote(str(ts))}')
            last_err = None
            for attempt in range(args.retries):
                try:
                    r = s.get(u, timeout=args.timeout)
                    if r.status_code in (429, 500, 502, 503, 504):
                        raise RuntimeError(f'HTTP {r.status_code}')
                    j = r.json()
                    break
                except Exception as e:  # noqa: BLE001
                    last_err = e
                    time.sleep(2 ** attempt)
            else:
                raise RuntimeError(f'tag_items {tid}: {last_err}')
            res = _check(j, f'tag_items {tid}')
            page = res.get('items') or []
            fresh = 0
            for it in page:
                gid = it.get('goods_id')
                if not gid:
                    continue
                rec = items.get(gid)
                if rec is None:
                    items[gid] = {
                        'id': gid,
                        'title': (it.get('title') or '').replace('\n', ' ').strip(),
                        'imgs': it.get('imgs') or it.get('imgsSrc') or [],
                        'ts': it.get('time_stamp') or it.get('update_time') or 0,
                        'tagId': tid,
                        'tagIds': [tid],
                    }
                    fresh += 1
                elif tid not in rec.get('tagIds', []):
                    rec.setdefault('tagIds', [rec.get('tagId')]).append(tid)
                    fresh += 1
            pages += 1
            pg = res.get('pagination') or {}
            nxt = pg.get('pageTimestamp')
            if not pg.get('isLoadMore') or not fresh or not nxt or str(nxt) == str(ts):
                break
            ts = nxt
            if pages % 20 == 0 and args.upload:
                cursors[str(tid)] = ts
                state.update({'cursors': cursors, 'done': sorted(done), 'tagIndex': idx,
                              'fetched': len(items), 'updatedAt': int(time.time())})
                _save_state(src, args, state, items)
            time.sleep(args.sleep)
        cursors[str(tid)] = ''
        done.add(tid)
        state.update({'cursors': cursors, 'done': sorted(done), 'tagIndex': idx,
                      'fetched': len(items), 'updatedAt': int(time.time())})
        print(f'  tag {idx + 1}/{len(tags)} {t.get("tagName")} fetched={len(items)} pages={pages}', flush=True)
        if args.upload:
            _save_state(src, args, state, items)
    print(f'  tags={len(tags)} fetched={len(items)}', flush=True)
    return items, tags


def fetch_proxy(src, args, state):
    import requests
    proxy = args.proxy_url or src.get('proxy') or PROXY
    album = src['album']
    s = requests.Session()
    s.headers.update({'User-Agent': UA})
    tags = proxy_tags(src, args)
    items, seen = {}, set()
    if args.resume:
        for it in _load_partial(src, args):
            items[it['id']] = it
            seen.add(it['id'])
    ts = state.get('cursor') or ''
    pages = 0
    last_good = state.get('lastGood') or 0
    while pages < args.max_pages:
        url = f'{proxy}?album={album}&op=items&ts={urllib.parse.quote(str(ts))}'
        last_err = None
        for attempt in range(args.retries):
            try:
                r = s.get(url, timeout=args.timeout)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise RuntimeError(f'HTTP {r.status_code}')
                j = r.json()
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                time.sleep(2 ** attempt)
        else:
            raise RuntimeError(f'items: {last_err}')
        res = _check(j, f'items ts={ts}')
        page = res.get('items') or []
        fresh = 0
        for it in page:
            gid = it.get('goods_id')
            if gid and gid not in seen:
                seen.add(gid)
                items[gid] = {
                    'id': gid,
                    'title': (it.get('title') or '').replace('\n', ' ').strip(),
                    'imgs': it.get('imgs') or it.get('imgsSrc') or [],
                    'ts': it.get('time_stamp') or it.get('update_time') or 0,
                }
                fresh += 1
        pages += 1
        pg = res.get('pagination') or {}
        nxt = pg.get('pageTimestamp')
        if not pg.get('isLoadMore') or not fresh or not nxt or str(nxt) == str(ts):
            break
        ts = nxt
        state.update({'cursor': str(ts), 'fetched': len(items), 'pages': pages,
                      'updatedAt': int(time.time())})
        if pages % 50 == 0:
            print(f'  pages={pages} fetched={len(items)}', flush=True)
            if args.upload:
                _save_state(src, args, state, items)
        time.sleep(args.sleep)
    print(f'  pages={pages} fetched={len(items)} tags={len(tags)}', flush=True)
    return items, tags


def _state_key(src):
    return f"raw/{src['id']}/state.json"


def _partial_key(src):
    return f"raw/{src['id']}/partial.json.gz"


def _save_state(src, args, state, items=None):
    from lib import r2
    r2.put_json_gz(_state_key(src), state)
    if items is not None:
        r2.put_json_gz(_partial_key(src), list(items.values()))


def _load_state(src, args):
    from lib import r2
    try:
        if r2.exists(_state_key(src)):
            return r2.get_json_gz(_state_key(src))
    except Exception:  # noqa: BLE001
        pass
    return {}


def _load_partial(src, args):
    from lib import r2
    try:
        if r2.exists(_partial_key(src)):
            return r2.get_json_gz(_partial_key(src))
    except Exception:  # noqa: BLE001
        pass
    return []


def _last_good_count(src):
    from lib import r2
    if not r2.r2_enabled():
        return 0
    key = f"raw/latest/{src['id']}/meta.json"
    try:
        if r2.exists(key):
            return int(r2.get_json_gz(key).get('count') or 0)
    except Exception:  # noqa: BLE001
        pass
    return 0


def _publish_latest(src, args, items, tags):
    from lib import r2
    if not args.upload:
        return
    prefix = f"raw/latest/{src['id']}"
    r2.put_json_gz(f'{prefix}/items.json.gz', list(items.values()))
    if tags:
        r2.put_json_gz(f'{prefix}/tags.json.gz', tags)
    r2.put_json_gz(f'{prefix}/meta.json',
                   {'source': src['id'], 'count': len(items), 'fetchedAt': int(time.time()),
                    'runId': args.run_id, 'tags': len(tags or [])})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', required=True)
    ap.add_argument('--run-id', default=os.environ.get('GITHUB_RUN_ID', 'local'))
    ap.add_argument('--work-dir', default=os.path.join(ROOT, '.work'))
    ap.add_argument('--proxy-url', default='')
    ap.add_argument('--resume', action='store_true')
    ap.add_argument('--force-restart', action='store_true')
    ap.add_argument('--upload', action='store_true')
    ap.add_argument('--max-pages', type=int, default=20000)
    ap.add_argument('--max-pages-per-tag', type=int, default=1000)
    ap.add_argument('--min-ratio', type=float, default=0.60)
    ap.add_argument('--sleep', type=float, default=0.05)
    ap.add_argument('--timeout', type=int, default=40)
    ap.add_argument('--retries', type=int, default=3)
    ap.add_argument('--simulate-failure', default='')
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()

    if args.upload and not os.environ.get('R2_BUCKET'):
        args.upload = False
    src = get_source(args.source)
    if src.get('enabled') is False and not args.force:
        print(f'SKIP disabled source {src["id"]}', flush=True)
        return 0
    out_dir = os.path.join(args.work_dir, 'raw', src['id'])
    os.makedirs(out_dir, exist_ok=True)

    if args.simulate_failure == src['id']:
        print(f'SIMULATED failure for {src["id"]}', flush=True)
        _write_summary(args, src, {'ok': False, 'error': 'simulated'})
        return 3

    state = {} if args.force_restart else (_load_state(src, args) if args.resume else {})
    t0 = time.time()
    try:
        if src['mode'] == 'public':
            items, tags = fetch_muzi(src, args, state)
        elif src.get('tagFetch'):
            items, tags = fetch_proxy_tags(src, args, state)
        else:
            items, tags = fetch_proxy(src, args, state)
    except Exception as e:  # noqa: BLE001
        print(f'FETCH FAILED {src["id"]}: {e}', flush=True)
        _write_summary(args, src, {'ok': False, 'error': str(e)[:300]})
        return 3

    count = len(items)
    expected = int(src.get('expectedCount') or 0)
    last_good = _last_good_count(src)
    ratio_expected = count / expected if expected else 1
    ratio_last = count / last_good if last_good else 1
    ok = ratio_expected >= args.min_ratio and ratio_last >= args.min_ratio
    summary = {'ok': ok, 'source': src['id'], 'count': count, 'expected': expected,
               'lastGood': last_good, 'ratioExpected': round(ratio_expected, 3),
               'ratioLast': round(ratio_last, 3), 'seconds': int(time.time() - t0)}
    _write_summary(args, src, summary)
    print(f"FETCH {src['id']} items={count} expected={expected} "
          f"ratio={ratio_expected:.2f} lastGood={last_good} ok={ok} "
          f"in {summary['seconds']}s", flush=True)

    records = list(items.values())
    with open(os.path.join(out_dir, 'items.json'), 'w', encoding='utf-8') as f:
        json.dump(records, f, ensure_ascii=False, separators=(',', ':'))
    if tags:
        with open(os.path.join(out_dir, 'tags.json'), 'w', encoding='utf-8') as f:
            json.dump(tags, f, ensure_ascii=False, separators=(',', ':'))

    if not ok:
        return 4
    _publish_latest(src, args, items, tags)
    if args.upload:
        try:
            from lib import r2
            r2.delete(_partial_key(src))
            r2.delete(_state_key(src))
        except Exception:  # noqa: BLE001
            pass
    if args.upload:
        from lib import r2
        raw = json.dumps(records, ensure_ascii=False, separators=(',', ':')).encode()
        r2.put_bytes(f"raw/{src['id']}/{args.run_id}/items.json.gz",
                     gzip.compress(raw, 6), 'application/gzip')
    return 0


def _write_summary(args, src, payload):
    path = os.path.join(args.work_dir, f"fetch-{src['id']}.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    sys.exit(main())

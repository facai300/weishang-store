#!/usr/bin/env python3
"""Fetch tags and tag-filtered items from the public WeShop storefront.

The store album is public: a guest `token` cookie is set by the store page.
Tag filtering uses POST body `tagList=[tagId]` (GET tagId is ignored).

Usage:
  python3 scripts/fetch_album.py --out data/raw --max-tags 1
  python3 scripts/fetch_album.py --out data/raw            # all 148 tags
"""
import argparse
import json
import os
import sys
import time

import requests

STORE = 'https://a202509022200501892002695.wgstores.com'
ALBUM = '_ddZqflNyUHyJC6Vnm_y5_PRgJqKEiwZhTohvppw'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126 Safari/537.36')


def session():
    s = requests.Session()
    s.headers.update({'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9'})
    s.get(f'{STORE}/weshop/store/A202509022200501892002695', timeout=30)
    if 'token' not in s.cookies:
        raise RuntimeError('guest token cookie not set')
    return s


def get_tags(s, album=None):
    a = album or ALBUM
    u = f'{STORE}/commodity/tags?albumId={a}&transLang=zh&hasVideo=0&hideUnCategorized=true'
    j = s.get(u, timeout=30).json()
    if j.get('errcode') != 0:
        raise RuntimeError(f'tags failed: {j}')
    return j['result']['allTags']


def get_tag_items(s, tag_id, max_pages=500, album=None):
    a = album or ALBUM
    base = (f'{STORE}/album/personal/all?searchValue=&searchImg=&startDate=&endDate='
            f'&transLang=zh&requestDataType=&slipType=0&timestamp={{ts}}'
            f'&tagUnion=false&albumId={a}&auditPassword=')
    ts = ''
    seen = set()
    out = []
    pages = 0
    while pages < max_pages:
        r = s.post(base.format(ts=ts), data={'tagList': json.dumps([tag_id])},
                   headers={'Content-Type': 'application/x-www-form-urlencoded'}, timeout=40)
        j = r.json()
        if j.get('errcode') != 0:
            raise RuntimeError(f'items failed tag={tag_id}: {j.get("errcode")} {j.get("errmsg")}')
        items = j.get('result', {}).get('items') or []
        fresh = 0
        for it in items:
            gid = it.get('goods_id')
            if gid and gid not in seen:
                seen.add(gid)
                imgs = it.get('imgs') or it.get('imgsSrc') or []
                out.append({
                    'id': gid,
                    'title': (it.get('title') or '').replace('\n', ' ').strip(),
                    'imgs': imgs,
                    'ts': it.get('time_stamp') or it.get('update_time') or 0,
                    'mark_code': it.get('mark_code') or '',
                    'tagId': tag_id,
                })
                fresh += 1
        pages += 1
        pg = j.get('result', {}).get('pagination') or {}
        nxt = pg.get('pageTimestamp')
        if not pg.get('isLoadMore') or not fresh or not nxt or nxt == ts:
            break
        ts = nxt
        time.sleep(0.05)
    return out, pages


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='data/raw')
    ap.add_argument('--max-tags', type=int, default=0)
    ap.add_argument('--tag-ids', default='')
    ap.add_argument('--max-pages', type=int, default=500)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    s = session()
    tags = get_tags(s)
    if args.tag_ids:
        wanted = {int(x) for x in args.tag_ids.split(',') if x.strip()}
        tags = [t for t in tags if t['tagId'] in wanted]
    if args.max_tags:
        tags = tags[:args.max_tags]

    json.dump(tags, open(os.path.join(args.out, 'tags.json'), 'w'), ensure_ascii=False, indent=1)
    print(f'tags={len(tags)}', flush=True)

    index = []
    total = 0
    t0 = time.time()
    for n, t in enumerate(tags, 1):
        items, pages = get_tag_items(s, t['tagId'], args.max_pages)
        total += len(items)
        index.append({'tagId': t['tagId'], 'tagName': t['tagName'],
                      'declared': t.get('itemCount', 0), 'fetched': len(items), 'pages': pages})
        json.dump(items, open(os.path.join(args.out, f"tag-{t['tagId']}.json"), 'w'),
                  ensure_ascii=False, separators=(',', ':'))
        print(f"[{n}/{len(tags)}] {t['tagName']} declared={t.get('itemCount')} "
              f"fetched={len(items)} pages={pages} total={total} {time.time()-t0:.0f}s", flush=True)

    json.dump(index, open(os.path.join(args.out, 'index.json'), 'w'), ensure_ascii=False, indent=1)
    mism = [x for x in index if x['declared'] != x['fetched']]
    print(f'DONE tags={len(tags)} items={total} mismatches={len(mism)}', flush=True)
    for x in mism[:20]:
        print('  MISMATCH', x, flush=True)


if __name__ == '__main__':
    sys.exit(main())

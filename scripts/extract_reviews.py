#!/usr/bin/env python3
"""Extract buyer-review items (country praise tags) from the raw snapshot.

Reads raw/latest/muzi/items.json.gz + tags.json.gz from R2 (or .work/raw/muzi),
keeps items tagged with the review tags in data/review_tags.json, and uploads
a compact reviews.json.gz to catalog/v/<buildId>/reviews.json.gz.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEW_CFG = os.path.join(ROOT, 'data', 'review_tags.json')
LIVE_BASE = 'https://weishang-store.pages.dev'


def hd(url):
    return re.sub(r'!320x320r|!\d+x\d+r', '!1080x1080r', url or '')


def live_build_id():
    req = urllib.request.Request(f'{LIVE_BASE}/catalog/manifest.json',
                                 headers={'User-Agent': 'weishang-store-reviews'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get('buildId') or ''


def load_raw(work_dir, source, r2_enabled):
    base = os.path.join(work_dir, 'raw', source)
    ip = os.path.join(base, 'items.json')
    if os.path.exists(ip):
        items = json.load(open(ip, encoding='utf-8'))
        tp = os.path.join(base, 'tags.json')
        tags = json.load(open(tp, encoding='utf-8')) if os.path.exists(tp) else []
        return items, tags, 'local'
    if r2_enabled:
        from lib import r2
        key = f'raw/latest/{source}/items.json.gz'
        if r2.exists(key):
            items = r2.get_json_gz(key)
            tk = f'raw/latest/{source}/tags.json.gz'
            tags = r2.get_json_gz(tk) if r2.exists(tk) else []
            return items, tags, 'r2'
    return [], [], 'missing'


def extract(cfg, raw_items, limit):
    tag_to_country = {int(c['tagId']): c for c in cfg['countries']}
    buckets = {c['id']: [] for c in cfg['countries']}
    for it in raw_items:
        tids = {int(x) for x in (it.get('tagIds') or ([it['tagId']] if it.get('tagId') else []))}
        hit = [tag_to_country[t] for t in tids if t in tag_to_country]
        if not hit:
            continue
        imgs = [hd(u) for u in (it.get('imgs') or []) if isinstance(u, str)]
        if not imgs:
            continue
        rec = {
            'id': it.get('id') or '',
            'ts': it.get('ts') or it.get('time_stamp') or 0,
            'title': (it.get('title') or '').strip()[:400],
            'images': imgs[:4],
        }
        for c in hit:
            buckets[c['id']].append(rec)
    out = []
    for c in cfg['countries']:
        rows = sorted(buckets[c['id']], key=lambda x: -(x.get('ts') or 0))
        out.append({
            **{k: c.get(k) for k in ('id', 'tagId', 'flag', 'title', 'subtitle', 'cta')},
            'count': len(rows),
            'items': rows[:limit],
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work-dir', default=os.path.join(ROOT, '.work'))
    ap.add_argument('--config', default=REVIEW_CFG)
    ap.add_argument('--build-id', default='')
    ap.add_argument('--limit', type=int, default=120)
    ap.add_argument('--upload', action='store_true')
    ap.add_argument('--out', default='')
    args = ap.parse_args()

    cfg = json.load(open(args.config, encoding='utf-8'))
    r2_enabled = bool(os.environ.get('R2_BUCKET'))
    source = cfg.get('source') or 'muzi'
    raw_items, tags, where = load_raw(args.work_dir, source, r2_enabled)
    print(f'reviews raw source={where} items={len(raw_items)} tags={len(tags)}', flush=True)
    if not raw_items:
        print('::error::no raw items found for review extraction', flush=True)
        return 1
    countries = extract(cfg, raw_items, args.limit)
    build_id = args.build_id or live_build_id()
    payload = {
        'updatedAt': int(time.time()),
        'buildId': build_id,
        'countries': countries,
    }
    summary = {c['id']: {'count': c['count'], 'shown': len(c['items'])} for c in countries}
    print(f'REVIEWS build={build_id} {summary}', flush=True)
    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        json.dump(payload, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False)
    if args.upload:
        from lib import r2
        key = f'catalog/v/{build_id}/reviews.json.gz'
        r2.put_json_gz(key, payload)
        print(f'REVIEWS uploaded {key}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())

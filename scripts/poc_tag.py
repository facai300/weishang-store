#!/usr/bin/env python3
"""Build a POC catalog using the album's own tag groups.

Tag groups come from /commodity/tags result.tagGroups:
  Down Jackets / Clothing / Sneakers / Bags / Niche Sneakers /
  Women / Men / Watches / Belts / Accessories

Usage:
  python3 scripts/poc_tag.py --tag-ids 93166766,93165962,93165548,93165567,93166747
  python3 scripts/poc_tag.py --tag-ids ... --reuse-r2
"""
import argparse
import io
import json
import os
import re
import sys
import urllib.request
from collections import defaultdict

from PIL import Image, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_album import session, get_tags, get_tag_items  # noqa: E402
from lib.common import CAT, OUT, slug, hd, fetch_image, cutout, upload_r2, cover_key, cover_url
from lib.sources import get_source
from lib.brands import load_registry
from lib.classify import brand_evidence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GROUPS_PATH = os.path.join(ROOT, 'data', 'tag_groups.json')
SRC = get_source('muzi')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
CHUNK = 50


def item_record(it, section_id, leaf, leaf_name, clean_url, title_fallback=False):
    imgs = [hd(u) for u in (it.get('imgs') or []) if isinstance(u, str)]
    if not imgs:
        return None
    tag_hit = load_registry().match_tag(leaf_name) or {}
    brand, rule, tier = tag_hit.get('brand', ''), tag_hit.get('rule', ''), tag_hit.get('tier', 0)
    if not brand and title_fallback:
        ev = brand_evidence(it.get('title') or '', source='muzi', section=section_id) or {}
        if ev and ev.get('tier', 0) >= 65:
            brand, rule, tier = ev['brand'], ev.get('rule', ''), ev.get('tier', 0)
    return {
        'id': it['id'],
        'title': it.get('title') or it['id'],
        'titleShort': (it.get('title') or it['id'])[:80],
        'description': it.get('title') or it['id'],
        'image': imgs[0],
        'images': imgs,
        'cleanImage': clean_url,
        'galleryImages': imgs,
        'detailImages': imgs,
        'section': section_id,
        'leaf': leaf,
        'leafName': leaf_name,
        'brand': brand,
        'brandRule': rule,
        'brandTier': tier,
        'type': '',
        'source': '木子',
        'ts': it.get('ts') or 0,
        'price': None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag-ids', required=True)
    ap.add_argument('--reuse-r2', action='store_true')
    ap.add_argument('--legacy-keys', action='store_true')
    ap.add_argument('--title-fallback', action='store_true')
    args = ap.parse_args()

    wanted = [int(x) for x in args.tag_ids.split(',') if x.strip()]
    groups = json.load(open(GROUPS_PATH))
    sections = groups['sections']
    tag_to_sections = defaultdict(list)
    for s in sections:
        for tid in s['tags']:
            tag_to_sections[tid].append(s)

    s = session()
    album = SRC['storeAlbum']
    tags = {t['tagId']: t for t in get_tags(s, album)}
    public = os.environ.get('R2_PUBLIC_BASE', '').rstrip('/')
    clean_dir = '/tmp/poc-clean'
    os.makedirs(clean_dir, exist_ok=True)
    os.makedirs(os.path.join(CAT, 'leaves'), exist_ok=True)
    for f in os.listdir(os.path.join(CAT, 'leaves')):
        os.remove(os.path.join(CAT, 'leaves', f))

    unique_items = {}
    clean_urls = {}
    fetched = {}
    for tid in wanted:
        if tid not in tags:
            print('missing tag', tid, flush=True)
            continue
        items, pages = get_tag_items(s, tid, album=album)
        fetched[tid] = items
        print(f"fetched {tags[tid]['tagName']} declared={tags[tid].get('itemCount')} "
              f"items={len(items)} pages={pages}", flush=True)
        for it in items:
            unique_items.setdefault(it['id'], it)

    # clean/upload once per unique item
    okc = 0
    for n, (iid, it) in enumerate(unique_items.items(), 1):
        if args.reuse_r2:
            clean_urls[iid] = cover_url(public, SRC['id'], iid, legacy=args.legacy_keys)
            continue
        imgs = [hd(u) for u in (it.get('imgs') or []) if isinstance(u, str)]
        if not imgs:
            clean_urls[iid] = ''
            continue
        try:
            dst = os.path.join(clean_dir, f'{iid}.webp')
            cutout(imgs[0], dst)
            upload_r2(dst, cover_key(SRC['id'], iid, legacy=args.legacy_keys))
            clean_urls[iid] = cover_url(public, SRC['id'], iid, legacy=args.legacy_keys)
            okc += 1
        except Exception as e:
            clean_urls[iid] = ''
            print('  clean/upload fail', iid, str(e)[:80], flush=True)
        if n % 25 == 0:
            print(f'  clean {n}/{len(unique_items)} ok={okc}', flush=True)

    # build leaves per seller group
    section_leaves = defaultdict(list)
    all_items = {}
    for sec in sections:
        sid = sec['id']
        for tid in sec['tags']:
            if tid not in fetched or tid not in tags:
                continue
            name = tags[tid]['tagName']
            leaf = f"{sid}-{slug(name)}"
            records = []
            for it in fetched[tid]:
                rec = item_record(it, sid, leaf, name, clean_urls.get(it['id'], ''),
                                  title_fallback=args.title_fallback)
                if rec:
                    records.append(rec)
                    all_items.setdefault(rec['id'], rec)
            if not records:
                continue
            chunks = []
            for n in range(0, len(records), CHUNK):
                rel = f'catalog/leaves/{leaf}-{n // CHUNK:03d}.json'
                json.dump({'items': records[n:n + CHUNK]}, open(os.path.join(OUT, rel), 'w'), ensure_ascii=False)
                chunks.append(rel)
            section_leaves[sid].append({
                'id': leaf, 'name': name, 'count': len(records),
                'cover': records[0]['image'], 'coverClean': records[0]['cleanImage'],
                'chunks': chunks,
            })

    out_sections = []
    for sec in sections:
        leaves = section_leaves.get(sec['id']) or []
        if not leaves:
            continue
        leaves.sort(key=lambda x: -x['count'])
        out_sections.append({'id': sec['id'], 'name': sec['name'], 'leaves': leaves})

    manifest = {
        'store': {
            'name': '木子',
            'subtitle': 'Footwear · Clothing · Bags · Watches · Accessories',
            'contact': {'whatsapp': '', 'wechat': '', 'note': '请配置 WhatsApp/微信'},
            'totalItems': len(all_items),
        },
        'sections': out_sections,
        'sources': [{'name': '木子', 'count': len(all_items)}],
    }
    json.dump(manifest, open(os.path.join(CAT, 'manifest.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(list(all_items.values()), open(os.path.join(CAT, 'search-index.json'), 'w'), ensure_ascii=False)
    print(f'DONE sections={len(out_sections)} leaves={sum(len(x["leaves"]) for x in out_sections)} '
          f'unique_items={len(all_items)} clean_ok={okc}', flush=True)
    for x in out_sections:
        print(' ', x['name'], [(l['name'], l['count']) for l in x['leaves']], flush=True)


if __name__ == '__main__':
    main()

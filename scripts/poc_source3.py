#!/usr/bin/env python3
"""Source3 (腰带货源): one Belts section, split by brand."""
import argparse, json, os, sys, urllib.parse
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib.common import CAT, OUT, slug, hd, fetch_json, cutout, upload_r2, cover_key, cover_url, write_chunks
from lib.sources import get_source, PROXY
from lib.classify import is_belt_product, belt_brand, brand_evidence

SRC = get_source('belts')
ALBUM = SRC['album']
SECTION_ID = SRC.get('targetSection', 'belts')
SECTION_NAME = 'Belts'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-items', type=int, default=300)
    ap.add_argument('--reuse-r2', action='store_true')
    ap.add_argument('--fragment', action='store_true')
    ap.add_argument('--legacy-keys', action='store_true')
    args = ap.parse_args()
    cat_dir = os.path.join(OUT, 'catalog-src3') if args.fragment else CAT
    prefix = 'catalog-src3' if args.fragment else 'catalog'
    os.makedirs(os.path.join(cat_dir, 'leaves'), exist_ok=True)
    for f in os.listdir(os.path.join(cat_dir, 'leaves')):
        os.remove(os.path.join(cat_dir, 'leaves', f))

    items, seen, ts = [], set(), '-1'
    for _ in range(300):
        j = fetch_json(f'{PROXY}?album={ALBUM}&op=items&ts={urllib.parse.quote(str(ts))}')
        for it in (j.get('result', {}).get('items') or []):
            gid = it.get('goods_id')
            if gid and gid not in seen:
                seen.add(gid)
                items.append({'id': gid, 'title': (it.get('title') or '').replace('\n', ' ').strip(),
                              'imgs': it.get('imgs') or [], 'ts': it.get('time_stamp') or 0})
        pg = j.get('result', {}).get('pagination') or {}
        nxt = pg.get('pageTimestamp')
        if len(items) >= args.max_items or not pg.get('isLoadMore') or not nxt or str(nxt) == str(ts):
            break
        ts = nxt
    items = items[:args.max_items]
    print(f'fetched={len(items)}', flush=True)

    public = os.environ.get('R2_PUBLIC_BASE', '').rstrip('/')
    clean_dir = '/tmp/poc3-clean'
    os.makedirs(clean_dir, exist_ok=True)
    buckets = defaultdict(list)
    okc = dropped = 0
    for n, it in enumerate(items, 1):
        if not is_belt_product(it['title']):
            dropped += 1
            continue
        ev = brand_evidence(it['title'], source=SRC['id'], section=SECTION_ID) or {}
        brand = ev.get('brand', '')
        bucket = brand or 'Other'
        imgs = [hd(u) for u in it['imgs'] if isinstance(u, str)]
        if not imgs:
            dropped += 1
            continue
        iid = it['id']
        clean_url = cover_url(public, SRC['id'], iid, legacy=args.legacy_keys)
        if not args.reuse_r2:
            try:
                dst = os.path.join(clean_dir, f'{iid}.webp')
                cutout(imgs[0], dst)
                upload_r2(dst, cover_key(SRC['id'], iid, legacy=args.legacy_keys))
                okc += 1
            except Exception as e:
                clean_url = ''
                print('  clean/upload fail', iid, str(e)[:80], flush=True)
        buckets[bucket].append({
            'id': iid, 'title': it['title'], 'titleShort': it['title'][:80], 'description': it['title'],
            'image': imgs[0], 'images': imgs, 'cleanImage': clean_url,
            'galleryImages': imgs, 'detailImages': imgs,
            'section': SECTION_ID, 'leaf': f'{SECTION_ID}-{slug(bucket)}', 'leafName': bucket,
            'brand': brand, 'brandRule': ev.get('rule', ''), 'type': 'belt', 'source': SRC['name'], 'ts': it['ts'], 'price': None,
        })
        if n % 20 == 0:
            print(f'  {n}/{len(items)} clean_ok={okc}', flush=True)

    order = sorted(buckets.keys(), key=lambda k: -len(buckets[k]))
    leaves, all_items = [], {}
    for brand in order:
        records = buckets[brand]
        leaf_id = f'{SECTION_ID}-{slug(brand)}'
        chunks = write_chunks(os.path.join(cat_dir, 'leaves'), prefix, leaf_id, records)
        for r in records:
            all_items.setdefault(r['id'], r)
        leaves.append({'id': leaf_id, 'name': brand, 'count': len(records),
                       'cover': records[0]['image'], 'coverClean': records[0]['cleanImage'],
                       'chunks': chunks, 'brands': []})

    manifest = {
        'store': {'name': SRC['name'], 'subtitle': 'Belts by brand',
                  'contact': {'whatsapp': '', 'wechat': '', 'note': '请配置 WhatsApp/微信'},
                  'totalItems': len(all_items)},
        'sections': [{'id': SECTION_ID, 'name': SECTION_NAME, 'leaves': leaves}],
        'sources': [{'name': SRC['name'], 'count': len(all_items)}],
    }
    json.dump(manifest, open(os.path.join(cat_dir, 'manifest.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(list(all_items.values()), open(os.path.join(cat_dir, 'search-index.json'), 'w'), ensure_ascii=False)
    print(f'DONE items={len(all_items)} dropped={dropped} leaves={len(leaves)} clean_ok={okc}', flush=True)
    for l in leaves:
        print(f"  {l['name']}: {l['count']}", flush=True)


if __name__ == '__main__':
    main()

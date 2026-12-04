#!/usr/bin/env python3
"""Source2 (太子男装): clothing by type, brand as a filter."""
import argparse, json, os, sys, urllib.parse
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib.common import CAT, OUT, slug, hd, fetch_json, cutout, upload_r2, cover_key, cover_url, write_chunks
from lib.sources import get_source, PROXY
from lib.classify import clothing_type, CLOTHING_TYPES, brand_evidence

SRC = get_source('taizi')
ALBUM = SRC['album']
SECTION_ID = SRC.get('targetSection', 'clothing')
SECTION_NAME = 'Clothing'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-items', type=int, default=300)
    ap.add_argument('--reuse-r2', action='store_true')
    ap.add_argument('--fragment', action='store_true')
    ap.add_argument('--legacy-keys', action='store_true')
    args = ap.parse_args()
    cat_dir = os.path.join(OUT, 'catalog-src2') if args.fragment else CAT
    prefix = 'catalog-src2' if args.fragment else 'catalog'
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
    clean_dir = '/tmp/poc2-clean'
    os.makedirs(clean_dir, exist_ok=True)
    buckets = defaultdict(list)
    okc = dropped = 0
    for n, it in enumerate(items, 1):
        c = clothing_type(it['title'])
        if not c:
            dropped += 1
            continue
        leaf, leaf_name, _ = c
        ev = brand_evidence(it['title'], source=SRC['id'], section=SECTION_ID) or {}
        brand = ev.get('brand', '')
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
        buckets[leaf].append({
            'id': iid, 'title': it['title'], 'titleShort': it['title'][:80], 'description': it['title'],
            'image': imgs[0], 'images': imgs, 'cleanImage': clean_url,
            'galleryImages': imgs, 'detailImages': imgs,
            'section': SECTION_ID, 'leaf': f'{SECTION_ID}-{leaf}', 'leafName': leaf_name,
            'brand': brand, 'brandRule': ev.get('rule', ''), 'type': leaf, 'source': SRC['name'], 'ts': it['ts'], 'price': None,
        })
        if n % 20 == 0:
            print(f'  {n}/{len(items)} clean_ok={okc}', flush=True)

    type_order = {k: i for i, (k, _name, _rx) in enumerate(CLOTHING_TYPES)}
    order = sorted(buckets.keys(), key=lambda k: (type_order.get(k, 99), -len(buckets[k])))
    leaves, all_items = [], {}
    for key in order:
        records = buckets[key]
        leaf_id = f'{SECTION_ID}-{key}'
        chunks = write_chunks(os.path.join(cat_dir, 'leaves'), prefix, leaf_id, records)
        for r in records:
            all_items.setdefault(r['id'], r)
        bc = Counter(r['brand'] for r in records if r['brand'])
        leaves.append({'id': leaf_id, 'name': records[0]['leafName'], 'count': len(records),
                       'cover': records[0]['image'], 'coverClean': records[0]['cleanImage'],
                       'chunks': chunks, 'brands': [{'name': k, 'count': v} for k, v in bc.most_common()]})

    manifest = {
        'store': {'name': SRC['name'], 'subtitle': 'Clothing by type · brand filter',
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

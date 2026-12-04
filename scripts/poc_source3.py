#!/usr/bin/env python3
"""POC: 腰带货源 — one Belts section, split by brand.

Fetches through the Pages proxy, filters non-product collage images,
classifies the belt brand from the title, cuts out covers, uploads to R2,
and writes a fragment catalog.

Usage:
  python3 scripts/poc_source3.py --max-items 300
  python3 scripts/poc_source3.py --max-items 300 --reuse-r2
"""
import argparse
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import defaultdict

from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'public')
CAT = os.path.join(OUT, 'catalog')
ALBUM = '_dwbtGaQX2J7natZYtzud6PjpR1cAcADIoXtS7-g'
PROXY = 'https://weishang-store.pages.dev/szw2-x7k2m9'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
SECTION_ID = 'belts'
SECTION_NAME = 'Belts'
CHUNK = 50

BRANDS = [
    ('LV', [r'LV', r'LOUIS VUITTON', r'路易威登']),
    ('Chanel', [r'CHANEL', r'香奈儿', r'小香', r'香家', r'双C']),
    ('Gucci', [r'GUCCI', r'古驰', r'双G', r'\bGG\b']),
    ('Dior', [r'DIOR', r'迪奥']),
    ('YSL', [r'YSL', r'SAINT LAURENT', r'圣罗兰']),
    ('Hermes', [r'HERMES', r'爱马仕']),
    ('Celine', [r'CELINE', r'赛琳']),
    ('Amiri', [r'AMIRI', r'爱美丽']),
    ('Tom Ford', [r'TOM FORD', r'汤姆福特', r'\bTF\b']),
    ('Balenciaga', [r'BALENCIAGA', r'巴黎世家']),
    ('Burberry', [r'BURBERRY', r'巴宝莉', r'巴宝利']),
    ('Ferragamo', [r'FERRAGAMO', r'菲拉格慕']),
    ('Bottega', [r'BOTTEGA', r'葆蝶']),
    ('Prada', [r'PRADA', r'普拉达']),
    ('Fendi', [r'FENDI', r'芬迪']),
    ('Versace', [r'VERSACE', r'范思哲']),
]
COLLAGE_RE = re.compile(r'组合图|下单图|集合图|当季爆款色|^2色|^3色|^2\.5$|^4\.0|^3\.5|^2\.5')
BELT_RE = re.compile(r'皮带|腰带|BELT|带扣|双G|双C|V扣', re.I)


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'other'


def hd(url):
    if not isinstance(url, str):
        return ''
    return re.sub(r'!320x320r', '!1080x1080r', url)


def fetch_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def fetch_image(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': 'https://www.szwego.com/'})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read()


def brand_of(title):
    s = title.upper()
    for name, pats in BRANDS:
        for p in pats:
            if p.isascii():
                if re.search(p, s):
                    return name
            elif p in title:
                return name
    return ''


def is_product(title):
    t = title.strip()
    if not t or COLLAGE_RE.search(t):
        return False
    return bool(brand_of(t)) and bool(BELT_RE.search(t))


_session = None


def get_session():
    global _session
    if _session is None:
        from rembg import new_session
        _session = new_session('u2net')
    return _session


def cutout(url, dst):
    from rembg import remove
    img = Image.open(io.BytesIO(fetch_image(url)))
    img = ImageOps.exif_transpose(img).convert('RGB')
    if max(img.size) > 1800:
        img.thumbnail((1800, 1800), Image.LANCZOS)
    out = remove(img, session=get_session(), post_process_mask=True)
    if out.mode != 'RGBA':
        out = out.convert('RGBA')
    bbox = out.getchannel('A').getbbox()
    if not bbox:
        raise RuntimeError('empty alpha')
    out = out.crop(bbox)
    w, h = out.size
    pad = int(max(w, h) * 0.06)
    canvas = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    canvas.paste(out, (pad, pad), out)
    canvas.thumbnail((480, 480), Image.LANCZOS)
    canvas.save(dst, 'WEBP', quality=88, method=6)


def upload_r2(path, key):
    import boto3
    s3 = boto3.client(
        's3', endpoint_url=os.environ['R2_ENDPOINT'],
        aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'],
        aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'],
        region_name='auto',
    )
    s3.upload_file(path, os.environ['R2_BUCKET'], key, ExtraArgs={
        'ContentType': 'image/webp',
        'CacheControl': 'public,max-age=31536000,immutable',
    })


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-items', type=int, default=300)
    ap.add_argument('--reuse-r2', action='store_true')
    ap.add_argument('--fragment', action='store_true')
    args = ap.parse_args()

    cat_dir = os.path.join(OUT, 'catalog-src3') if args.fragment else CAT
    prefix = 'catalog-src3' if args.fragment else 'catalog'

    items = []
    seen = set()
    ts = '-1'
    for _ in range(300):
        url = f'{PROXY}?album={ALBUM}&op=items&ts={urllib.parse.quote(str(ts))}'
        j = fetch_json(url)
        for it in (j.get('result', {}).get('items') or []):
            gid = it.get('goods_id')
            if not gid or gid in seen:
                continue
            seen.add(gid)
            items.append({
                'id': gid,
                'title': (it.get('title') or '').replace('\n', ' ').strip(),
                'imgs': it.get('imgs') or [],
                'ts': it.get('time_stamp') or 0,
            })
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
    os.makedirs(os.path.join(cat_dir, 'leaves'), exist_ok=True)
    for f in os.listdir(os.path.join(cat_dir, 'leaves')):
        os.remove(os.path.join(cat_dir, 'leaves', f))

    buckets = defaultdict(list)
    okc = 0
    dropped = 0
    for n, it in enumerate(items, 1):
        if not is_product(it['title']):
            dropped += 1
            continue
        brand = brand_of(it['title'])
        imgs = [hd(u) for u in it['imgs'] if isinstance(u, str)]
        if not imgs:
            dropped += 1
            continue
        iid = it['id']
        clean_url = f'{public}/covers/{iid}.webp' if public else ''
        if not args.reuse_r2:
            try:
                dst = os.path.join(clean_dir, f'{iid}.webp')
                cutout(imgs[0], dst)
                upload_r2(dst, f'covers/{iid}.webp')
                okc += 1
            except Exception as e:
                clean_url = ''
                print('  clean/upload fail', iid, str(e)[:80], flush=True)
        buckets[brand].append({
            'id': iid,
            'title': it['title'],
            'titleShort': it['title'][:80],
            'description': it['title'],
            'image': imgs[0],
            'images': imgs,
            'cleanImage': clean_url,
            'galleryImages': imgs,
            'detailImages': imgs,
            'section': SECTION_ID,
            'leaf': f'{SECTION_ID}-{slug(brand)}',
            'leafName': brand,
            'brand': brand,
            'type': 'belt',
            'source': '腰带货源',
            'ts': it.get('ts') or 0,
            'price': None,
        })
        if n % 20 == 0:
            print(f'  {n}/{len(items)} clean_ok={okc}', flush=True)

    order = sorted(buckets.keys(), key=lambda k: -len(buckets[k]))
    leaves = []
    all_items = {}
    for b in order:
        records = buckets[b]
        leaf_id = f'{SECTION_ID}-{slug(b)}'
        chunks = []
        for n in range(0, len(records), CHUNK):
            rel = f'{prefix}/leaves/{leaf_id}-{n // CHUNK:03d}.json'
            json.dump({'items': records[n:n + CHUNK]}, open(os.path.join(OUT, rel), 'w'), ensure_ascii=False)
            chunks.append(rel)
        for r in records:
            all_items.setdefault(r['id'], r)
        leaves.append({'id': leaf_id, 'name': b, 'count': len(records),
                       'cover': records[0]['image'], 'coverClean': records[0]['cleanImage'],
                       'chunks': chunks})

    manifest = {
        'store': {
            'name': '腰带货源',
            'subtitle': 'Belts by brand',
            'contact': {'whatsapp': '', 'wechat': '', 'note': '请配置 WhatsApp/微信'},
            'totalItems': len(all_items),
        },
        'sections': [{'id': SECTION_ID, 'name': SECTION_NAME, 'leaves': leaves}],
        'sources': [{'name': '腰带货源', 'count': len(all_items)}],
    }
    json.dump(manifest, open(os.path.join(cat_dir, 'manifest.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(list(all_items.values()), open(os.path.join(cat_dir, 'search-index.json'), 'w'), ensure_ascii=False)
    print(f'DONE items={len(all_items)} dropped={dropped} leaves={len(leaves)} clean_ok={okc}', flush=True)
    for l in leaves:
        print(f"  {l['name']}: {l['count']}", flush=True)


if __name__ == '__main__':
    main()

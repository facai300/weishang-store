#!/usr/bin/env python3
"""POC: 太子男装 source — jeans together, other clothing split by brand.

Fetches a sample through the Pages proxy (cookie stays in Cloudflare),
classifies titles, cuts out covers, uploads to R2, and writes a one-section
catalog ("Men's Clothing" with a Jeans leaf + brand leaves).

Usage:
  python3 scripts/poc_source2.py --max-items 300
  python3 scripts/poc_source2.py --max-items 300 --reuse-r2
"""
import argparse
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'public')
CAT = os.path.join(OUT, 'catalog')
ALBUM = '_dFytGXX6koo-d7WOM1mhUFsiF_M0LmkSoCA-ozA'
PROXY = 'https://weishang-store.pages.dev/szw2-x7k2m9'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
SECTION_ID = 'clothing'
SECTION_NAME = 'Clothing'
CHUNK = 50

BRANDS = [
    ('Loro Piana', [r'LORO\s*PIANA', r'诺悠翩雅', r'\bLP\b']),
    ('Brunello Cucinelli', [r'BRUNELLO', r'布鲁内罗', r'\bBC\b']),
    ('Bottega Veneta', [r'BOTTEGA', r'葆蝶', r'\bBV\b']),
    ('Burberry', [r'BURBERRY', r'BURB', r'巴宝莉', r'\bBBR\b']),
    ('Givenchy', [r'GIVENCHY', r'纪梵希', r'\bGVC\b']),
    ('Moncler', [r'MONCLER', r'蒙口', r'\bMON\b']),
    ('Ferragamo', [r'FERRAGAMO', r'菲拉格慕', r'\bFG\b']),
    ('Dolce & Gabbana', [r'DOLCE', r'D&G', r'杜嘉班纳', r'\bDG\b']),
    ('Thom Browne', [r'THOM\s*BROWNE', r'汤姆布朗', r'\bTB\b']),
    ('Stone Island', [r'STONE\s*ISLAND', r'石头岛', r'\bSTO\b']),
    ('Versace', [r'VERSACE', r'范思哲', r'\bVER\b']),
    ('Valentino', [r'VALENTINO', r'华伦天奴', r'\bVLTN\b']),
    ('Saint Laurent', [r'SAINT\s*LAURENT', r'圣罗兰', r'\bYSL\b']),
    ('Tom Ford', [r'TOM\s*FORD', r'\bTF\b']),
    ('Z Zegna', [r'Z\s*ZEGNA', r'\bZZ\b', r'\bZz\b']),
    ('Zegna', [r'ZEGNA', r'杰尼亚']),
    ('Hermes', [r'HERMES', r'爱马仕', r'\bHER\b']),
    ('Louis Vuitton', [r'LOUIS\s*VUITTON', r'路易威登', r'\bLV\b']),
    ('Dior', [r'DIOR', r'迪奥', r'\bCD\b', r'\bDIO\b']),
    ('Prada', [r'PRADA', r'普拉达', r'PRAD', r'\bPD\b', r'PR~']),
    ('Fendi', [r'FENDI', r'芬迪', r'\bFD\b']),
    ('Loewe', [r'LOEWE', r'罗意威', r'\bLOE\b']),
    ('Gucci', [r'GUCCI', r'GUCC', r'古驰', r'\bGUC\b']),
    ('Celine', [r'CELINE', r'赛琳']),
    ('Ralph Lauren', [r'RAH\s*LAUREN', r'RALPH\s*LAUREN']),
    ('Amiri', [r'AMIRI', r'\bAMI\b']),
    ('Boss', [r'\bBOSS\b']),
    ('Armani', [r'ARMANI', r'阿玛尼', r'\bAJ\b']),
    ('Chanel', [r'CHANEL', r'香奈儿']),
]
TYPES = [
    ('jeans', 'Jeans', re.compile(r'牛仔|JEANS|DENIM', re.I)),
    ('shorts', 'Shorts', re.compile(r'短裤|SHORTS', re.I)),
    ('down', 'Down Jacket', re.compile(r'羽绒|棉服|DOWN', re.I)),
    ('jacket', 'Jacket', re.compile(r'夹克|外套|JACKET', re.I)),
    ('hoodie', 'Hoodie', re.compile(r'卫衣|HOODIE', re.I)),
    ('sweater', 'Sweater', re.compile(r'毛衣|针织|SWEATER|KNIT', re.I)),
    ('shirt', 'Shirt', re.compile(r'衬衫|衬衣|SHIRT', re.I)),
    ('tshirt', 'T-Shirt', re.compile(r'短袖|T恤|T-SHIRT|TEE', re.I)),
    ('polo', 'Polo', re.compile(r'POLO', re.I)),
    ('suit', 'Suit', re.compile(r'西装|西服|套装|SUIT', re.I)),
    ('vest', 'Waistcoat', re.compile(r'马甲|背心|VEST|WAISTCOAT', re.I)),
    ('windbreaker', 'Windbreaker', re.compile(r'冲锋衣|WIND\s*BREAKER', re.I)),
    ('women', 'Women', re.compile(r'女装|LADIES', re.I)),
    ('kids', 'Kids', re.compile(r'童装|CHILDREN', re.I)),
    ('pants', 'Pants', re.compile(r'休闲裤|西裤|长裤|裤', re.I)),
]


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
            if re.search(p, s):
                return name
    return ''


def classify(title):
    for key, name, rx in TYPES:
        if rx.search(title):
            brand = '' if key == 'jeans' else brand_of(title)
            return (key, name, brand)
    return None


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

    cat_dir = os.path.join(OUT, 'catalog-src2') if args.fragment else CAT
    prefix = 'catalog-src2' if args.fragment else 'catalog'

    items = []
    seen = set()
    ts = '-1'
    for _ in range(200):
        url = f'{PROXY}?album={ALBUM}&op=items&ts={urllib.parse.quote(str(ts))}'
        j = fetch_json(url)
        arr = j.get('result', {}).get('items') or []
        for it in arr:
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
    clean_dir = '/tmp/poc2-clean'
    os.makedirs(clean_dir, exist_ok=True)
    os.makedirs(os.path.join(cat_dir, 'leaves'), exist_ok=True)
    for f in os.listdir(os.path.join(cat_dir, 'leaves')):
        os.remove(os.path.join(cat_dir, 'leaves', f))

    buckets = defaultdict(list)
    clean_urls = {}
    dropped = 0
    for n, it in enumerate(items, 1):
        c = classify(it['title'])
        if not c:
            dropped += 1
            continue
        leaf, leaf_name, brand = c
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
                clean_urls[iid] = clean_url
            except Exception as e:
                clean_url = ''
                print('  clean/upload fail', iid, str(e)[:80], flush=True)
        buckets[leaf].append({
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
            'leaf': f'{SECTION_ID}-{leaf}',
            'leafName': leaf_name,
            'brand': brand,
            'type': leaf,
            'source': '太子男装',
            'ts': it.get('ts') or 0,
            'price': None,
        })
        if n % 20 == 0:
            print(f'  {n}/{len(items)} clean_ok={len(clean_urls)}', flush=True)

    type_order = {k: i for i, (k, _, _) in enumerate(TYPES)}
    order = sorted(buckets.keys(), key=lambda k: (type_order.get(k, 99), -len(buckets[k])))
    leaves = []
    all_items = {}
    for key in order:
        records = buckets.get(key) or []
        if not records:
            continue
        leaf_id = f'{SECTION_ID}-{key}'
        leaf_name = records[0]['leafName']
        chunks = []
        for n in range(0, len(records), CHUNK):
            rel = f'{prefix}/leaves/{leaf_id}-{n // CHUNK:03d}.json'
            json.dump({'items': records[n:n + CHUNK]}, open(os.path.join(OUT, rel), 'w'), ensure_ascii=False)
            chunks.append(rel)
        for r in records:
            all_items.setdefault(r['id'], r)
        brand_counts = Counter(r['brand'] for r in records if r.get('brand'))
        leaves.append({'id': leaf_id, 'name': leaf_name, 'count': len(records),
                       'cover': records[0]['image'], 'coverClean': records[0]['cleanImage'],
                       'chunks': chunks,
                       'brands': [{'name': k, 'count': v} for k, v in brand_counts.most_common()]})

    manifest = {
        'store': {
            'name': '太子男装',
            'subtitle': 'Clothing by type · brand filter',
            'contact': {'whatsapp': '', 'wechat': '', 'note': '请配置 WhatsApp/微信'},
            'totalItems': len(all_items),
        },
        'sections': [{'id': SECTION_ID, 'name': SECTION_NAME, 'leaves': leaves}],
        'sources': [{'name': '太子男装', 'count': len(all_items)}],
    }
    json.dump(manifest, open(os.path.join(cat_dir, 'manifest.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(list(all_items.values()), open(os.path.join(cat_dir, 'search-index.json'), 'w'), ensure_ascii=False)
    print(f'DONE items={len(all_items)} dropped={dropped} leaves={len(leaves)} clean_ok={len(clean_urls)}', flush=True)
    for l in leaves:
        print(f"  {l['name']}: {l['count']}", flush=True)


if __name__ == '__main__':
    main()

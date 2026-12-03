#!/usr/bin/env python3
"""Build a multi-tag POC catalog: fetch tag items, cut out covers, upload to R2.

Usage:
  python3 scripts/poc_tag.py --tag-ids 93166766,93165962,93165548,93165567,93166747
  python3 scripts/poc_tag.py --tag-ids 93166766 --no-upload
"""
import argparse
import io
import json
import os
import re
import sys
import urllib.request

import requests
from PIL import Image, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_album import session, get_tags, get_tag_items  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'public')
CAT = os.path.join(OUT, 'catalog')
TAGMAP = os.path.join(ROOT, 'data', 'tag_sections.json')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
SECTION_NAME = {'footwear': 'Footwear', 'clothing': 'Clothing', 'bags': 'Bags',
                'watches': 'Watches', 'accessories': 'Accessories'}
SECTION_ORDER = ['footwear', 'clothing', 'bags', 'watches', 'accessories']
CHUNK = 50


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'other'


def hd(url):
    if not isinstance(url, str):
        return ''
    return re.sub(r'!320x320r', '!1080x1080r', url)


def fetch_image(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': 'https://www.szwego.com/'})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read()


_session = None


def get_session():
    global _session
    if _session is None:
        from rembg import new_session
        _session = new_session('u2net')
    return _session


def cutout(url, dst):
    from rembg import remove
    raw = fetch_image(url)
    img = Image.open(io.BytesIO(raw))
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
        's3',
        endpoint_url=os.environ['R2_ENDPOINT'],
        aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'],
        aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'],
        region_name='auto',
    )
    s3.upload_file(path, os.environ['R2_BUCKET'], key, ExtraArgs={
        'ContentType': 'image/webp',
        'CacheControl': 'public,max-age=31536000,immutable',
    })


def build_tag(s, tag, meta, public, no_upload, clean_dir):
    items, pages = get_tag_items(s, tag['tagId'])
    section = meta['section']
    leaf = f"{section}-{slug(tag['tagName'])}"
    leaf_name = tag['tagName']
    print(f"tag={tag['tagName']} declared={tag.get('itemCount')} fetched={len(items)} "
          f"pages={pages} section={section}", flush=True)

    catalog = []
    okc = 0
    for n, it in enumerate(items, 1):
        imgs = [hd(u) for u in (it.get('imgs') or []) if isinstance(u, str)]
        if not imgs:
            continue
        iid = it['id']
        clean_url = f'{public}/covers/{iid}.webp' if public else ''
        if not no_upload:
            try:
                dst = os.path.join(clean_dir, f'{iid}.webp')
                cutout(imgs[0], dst)
                upload_r2(dst, f'covers/{iid}.webp')
                okc += 1
            except Exception as e:
                clean_url = ''
                print('  clean/upload fail', iid, str(e)[:80], flush=True)
        catalog.append({
            'id': iid,
            'title': it.get('title') or iid,
            'titleShort': (it.get('title') or iid)[:80],
            'description': it.get('title') or iid,
            'image': imgs[0],
            'images': imgs,
            'cleanImage': clean_url,
            'galleryImages': imgs,
            'detailImages': imgs,
            'section': section,
            'leaf': leaf,
            'leafName': leaf_name,
            'brand': leaf_name,
            'type': '',
            'source': '木子',
            'price': None,
        })
        if n % 20 == 0:
            print(f'  {n}/{len(items)} clean_ok={okc}', flush=True)

    return {'tag': tag, 'section': section, 'leaf': leaf, 'leafName': leaf_name,
            'items': catalog, 'pages': pages, 'clean_ok': okc}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag-id', type=int, default=0)
    ap.add_argument('--tag-ids', default='')
    ap.add_argument('--no-upload', action='store_true')
    args = ap.parse_args()

    ids = [int(x) for x in args.tag_ids.split(',') if x.strip()] if args.tag_ids else []
    if args.tag_id:
        ids.append(args.tag_id)
    if not ids:
        raise SystemExit('provide --tag-id or --tag-ids')

    tagmap = {x['tagId']: x for x in json.load(open(TAGMAP))}
    for i in ids:
        meta = tagmap.get(i)
        if not meta or meta['section'] in ('drop', 'review'):
            raise SystemExit(f'tag {i} is not a product tag: {meta}')

    s = session()
    tags = get_tags(s)
    by_id = {t['tagId']: t for t in tags}
    public = os.environ.get('R2_PUBLIC_BASE', '').rstrip('/')
    clean_dir = '/tmp/poc-clean'
    os.makedirs(clean_dir, exist_ok=True)
    os.makedirs(os.path.join(CAT, 'leaves'), exist_ok=True)
    for f in os.listdir(os.path.join(CAT, 'leaves')):
        os.remove(os.path.join(CAT, 'leaves', f))

    results = []
    for i in ids:
        tag = by_id.get(i)
        if not tag:
            print('tag missing', i, flush=True)
            continue
        results.append(build_tag(s, tag, tagmap[i], public, args.no_upload, clean_dir))

    # leaves/chunks
    leaves_by_section = {}
    all_items = {}
    for r in results:
        chunk_paths = []
        for n in range(0, len(r['items']), CHUNK):
            rel = f"catalog/leaves/{r['leaf']}-{n // CHUNK:03d}.json"
            json.dump({'items': r['items'][n:n + CHUNK]}, open(os.path.join(OUT, rel), 'w'), ensure_ascii=False)
            chunk_paths.append(rel)
        for it in r['items']:
            all_items.setdefault(it['id'], it)
        leaves_by_section.setdefault(r['section'], []).append({
            'id': r['leaf'], 'name': r['leafName'], 'count': len(r['items']),
            'cover': r['items'][0]['image'] if r['items'] else '',
            'coverClean': r['items'][0]['cleanImage'] if r['items'] else '',
            'chunks': chunk_paths,
        })

    sections = [{'id': s_id, 'name': SECTION_NAME[s_id], 'leaves': leaves_by_section[s_id]}
                for s_id in SECTION_ORDER if s_id in leaves_by_section]
    manifest = {
        'store': {
            'name': '木子',
            'subtitle': 'Footwear · Clothing · Bags · Watches · Accessories',
            'contact': {'whatsapp': '', 'wechat': '', 'note': '请配置 WhatsApp/微信'},
            'totalItems': len(all_items),
        },
        'sections': sections,
        'sources': [{'name': '木子', 'count': len(all_items)}],
    }
    json.dump(manifest, open(os.path.join(CAT, 'manifest.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(list(all_items.values()), open(os.path.join(CAT, 'search-index.json'), 'w'), ensure_ascii=False)
    print('DONE sections=' + ','.join(s['id'] for s in sections) +
          ' leaves=' + str(sum(len(s['leaves']) for s in sections)) +
          ' unique_items=' + str(len(all_items)), flush=True)
    for r in results:
        print(f"  {r['section']}/{r['leafName']}: items={len(r['items'])} clean_ok={r['clean_ok']}", flush=True)


if __name__ == '__main__':
    main()

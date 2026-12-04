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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'public')
CAT = os.path.join(OUT, 'catalog')
GROUPS_PATH = os.path.join(ROOT, 'data', 'tag_groups.json')
BRANDS_PATH = os.path.join(ROOT, 'data', 'brands.json')
BRAND_CANON = set(json.load(open(BRANDS_PATH))['aliases'].values())
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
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


def item_record(it, section_id, leaf, leaf_name, clean_url):
    imgs = [hd(u) for u in (it.get('imgs') or []) if isinstance(u, str)]
    if not imgs:
        return None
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
        'brand': leaf_name if leaf_name in BRAND_CANON else '',
        'type': '',
        'source': '木子',
        'ts': it.get('ts') or 0,
        'price': None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag-ids', required=True)
    ap.add_argument('--reuse-r2', action='store_true')
    args = ap.parse_args()

    wanted = [int(x) for x in args.tag_ids.split(',') if x.strip()]
    groups = json.load(open(GROUPS_PATH))
    sections = groups['sections']
    tag_to_sections = defaultdict(list)
    for s in sections:
        for tid in s['tags']:
            tag_to_sections[tid].append(s)

    s = session()
    tags = {t['tagId']: t for t in get_tags(s)}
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
        items, pages = get_tag_items(s, tid)
        fetched[tid] = items
        print(f"fetched {tags[tid]['tagName']} declared={tags[tid].get('itemCount')} "
              f"items={len(items)} pages={pages}", flush=True)
        for it in items:
            unique_items.setdefault(it['id'], it)

    # clean/upload once per unique item
    okc = 0
    for n, (iid, it) in enumerate(unique_items.items(), 1):
        if args.reuse_r2:
            clean_urls[iid] = f'{public}/covers/{iid}.webp' if public else ''
            continue
        imgs = [hd(u) for u in (it.get('imgs') or []) if isinstance(u, str)]
        if not imgs:
            clean_urls[iid] = ''
            continue
        try:
            dst = os.path.join(clean_dir, f'{iid}.webp')
            cutout(imgs[0], dst)
            upload_r2(dst, f'covers/{iid}.webp')
            clean_urls[iid] = f'{public}/covers/{iid}.webp' if public else ''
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
                rec = item_record(it, sid, leaf, name, clean_urls.get(it['id'], ''))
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

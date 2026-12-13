#!/usr/bin/env python3
"""Fetch watch-brand logos, normalise them and upload to R2.

Sources are public logo endpoints; anything that fails is simply skipped
and the site falls back to the product photo.
"""
import argparse
import io
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import r2  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126 Safari/537.36')
SIZE = 256


def site_icons(domain, session):
    """Apple-touch icons and og:image from the brand's own homepage."""
    import re
    out = []
    try:
        r = session.get(f'https://{domain}', timeout=20, headers={'User-Agent': UA})
        html = r.text[:400000]
        for m in re.finditer(r'<link[^>]+rel=["\'](?:apple-touch-icon(?:-precomposed)?)["\'][^>]*>', html, re.I):
            href = re.search(r'href=["\']([^"\']+)', m.group(0))
            if href:
                out.append(href.group(1))
    except Exception:  # noqa: BLE001
        pass
    fixed = []
    for u in out:
        if u.startswith('//'):
            u = 'https:' + u
        elif u.startswith('/'):
            u = f'https://{domain}{u}'
        if u.startswith('http'):
            fixed.append(u)
    return fixed


WIKI_API = 'https://en.wikipedia.org/api/rest_v1/page/summary/'


def wiki_logo(title, session):
    import time
    for attempt in range(3):
        try:
            path = urllib.parse.quote(title.replace(' ', '_'))
            r = session.get(WIKI_API + path, timeout=20, headers={'User-Agent': UA})
            if r.status_code == 429:
                time.sleep(4 * (attempt + 1))
                continue
            j = r.json()
            for key in ('originalimage', 'thumbnail'):
                src = (j.get(key) or {}).get('source') or ''
                low = src.lower()
                if src and '.jpg' not in low and '.jpeg' not in low:
                    return src.split('?')[0] + '?width=400'
        except Exception:  # noqa: BLE001
            return ''
    return ''


def sources(domain, session=None, wiki=''):
    out = []
    if session is not None and wiki:
        src = wiki_logo(wiki, session)
        if src:
            out.append(src)
    if session is not None:
        out += site_icons(domain, session)
    out += [
        f'https://logo.clearbit.com/{domain}?size={SIZE}&format=png',
        f'https://www.google.com/s2/favicons?domain={domain}&sz={SIZE}',
        f'https://icons.duckduckgo.com/ip3/{domain}.ico',
    ]
    return out


def normalise(data):
    from PIL import Image
    img = Image.open(io.BytesIO(data)).convert('RGBA')
    boxes = []
    alpha_box = img.getchannel('A').getbbox()
    if alpha_box:
        boxes.append(alpha_box)
    # artwork on white: trim near-white margins as well, keep the tighter box
    mask = img.convert('L').point(lambda p: 0 if p > 238 else 255).getbbox()
    if mask:
        boxes.append(mask)
    if boxes:
        bbox = min(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        img = img.crop(bbox)
    inner = int(SIZE * 0.9)
    scale = inner / max(img.width, img.height)
    img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))),
                     Image.LANCZOS)
    canvas = Image.new('RGBA', (SIZE, SIZE), (255, 255, 255, 255))
    canvas.alpha_composite(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2))
    out = io.BytesIO()
    canvas.convert('RGB').save(out, 'WEBP', quality=92)
    return out.getvalue()


def fetch(url, session):
    r = session.get(url, timeout=30, headers={'User-Agent': UA})
    if r.status_code != 200 or len(r.content) < 400:
        raise RuntimeError(f'HTTP {r.status_code} {len(r.content)}b')
    return r.content


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--out-dir', default='')
    args = ap.parse_args()

    import requests
    cfg = json.load(open(os.path.join(ROOT, 'data', 'brand_logos.json'), encoding='utf-8'))
    session = requests.Session()
    out_dir = args.out_dir or os.path.join(ROOT, '.work', 'logos')
    os.makedirs(out_dir, exist_ok=True)
    ok, failed = [], []
    import time
    for leaf_id, meta in cfg.items():
        time.sleep(0.6)
        slug = meta['slug']
        data = None
        for url in sources(meta['domain'], session, meta.get('wiki') or ''):
            try:
                data = normalise(fetch(url, session))
                break
            except Exception as e:  # noqa: BLE001
                last = e
        if not data:
            failed.append((slug, str(last)))
            print(f'  FAIL {slug}: {last}', flush=True)
            continue
        path = os.path.join(out_dir, f'{slug}.webp')
        open(path, 'wb').write(data)
        if not args.dry_run and r2.r2_enabled():
            r2.put_file(path, f'logos/watches/{slug}.webp', 'image/webp',
                        cache='public, max-age=31536000, immutable')
        ok.append(slug)
        print(f'  ok {slug} {len(data)}b', flush=True)
    print(f'LOGOS ok={len(ok)} failed={len(failed)}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import r2  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126 Safari/537.36')
SIZE = 256


def sources(domain):
    return [
        f'https://logo.clearbit.com/{domain}?size={SIZE}&format=png',
        f'https://www.google.com/s2/favicons?domain={domain}&sz={SIZE}',
        f'https://icons.duckduckgo.com/ip3/{domain}.ico',
    ]


def normalise(data):
    from PIL import Image
    img = Image.open(io.BytesIO(data)).convert('RGBA')
    # trim fully transparent margins, then pad to a white square
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    img.thumbnail((SIZE, SIZE), Image.LANCZOS)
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
    for leaf_id, meta in cfg.items():
        slug = meta['slug']
        data = None
        for url in sources(meta['domain']):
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

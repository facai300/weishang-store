#!/usr/bin/env python3
"""Cut out product covers with rembg and save transparent WebP files.

Usage:
  python3 scripts/clean_covers.py --model u2net --limit 10 --out-dir /tmp/clean-u2net --map /tmp/clean-u2net.json
  python3 scripts/clean_covers.py --model isnet-general-use
"""
import argparse
import hashlib
import io
import json
import multiprocessing
import os
import sys
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed

from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get('OUT_DIR') or os.path.join(ROOT, 'public')
INDEX = os.path.join(OUT, 'catalog', 'search-index.json')
DEFAULT_CLEAN = os.path.join(OUT, 'images', 'clean')
DEFAULT_MAP = os.path.join(OUT, 'catalog', 'clean-map.json')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36'
_session = None
_model = 'u2net'


def get_session():
    global _session
    if _session is None:
        from rembg import new_session
        _session = new_session(_model)
    return _session


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={
        'User-Agent': UA,
        'Referer': 'https://www.szwego.com/',
        'Accept': 'image/avif,image/webp,image/*,*/*;q=0.8',
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def load_source(src: str, fallback: str) -> Image.Image:
    last = None
    for candidate in (src, fallback):
        if not candidate:
            continue
        try:
            if str(candidate).startswith('http'):
                raw = fetch(candidate)
            else:
                with open(candidate, 'rb') as f:
                    raw = f.read()
            img = Image.open(io.BytesIO(raw))
            img = ImageOps.exif_transpose(img).convert('RGB')
            if max(img.size) > 1800:
                img.thumbnail((1800, 1800), Image.LANCZOS)
            return img
        except Exception as e:  # try next candidate
            last = e
    raise RuntimeError(f'cannot load source: {last}')


def alpha_stats(rgba: Image.Image):
    a = rgba.getchannel('A')
    hist = a.histogram()
    total = rgba.size[0] * rgba.size[1]
    coverage = sum(hist[16:]) / max(1, total)
    return coverage, a.getbbox()


def init_worker():
    global _session
    _session = None


def process_one(job):
    item_id, src, fallback, src_hash, out_dir, max_side = job
    t0 = time.time()
    img = load_source(src, fallback)
    from rembg import remove
    cut = remove(img, session=get_session(), post_process_mask=True)
    if cut.mode != 'RGBA':
        cut = cut.convert('RGBA')
    coverage, bbox = alpha_stats(cut)
    if coverage < 0.02:
        raise RuntimeError(f'alpha too small {coverage:.3f}')
    if coverage > 0.97:
        raise RuntimeError(f'alpha too large {coverage:.3f}')
    if not bbox:
        raise RuntimeError('empty alpha bbox')
    cut = cut.crop(bbox)
    w, h = cut.size
    pad = int(max(w, h) * 0.06)
    canvas = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    canvas.paste(cut, (pad, pad), cut)
    if max(canvas.size) > max_side:
        canvas.thumbnail((max_side, max_side), Image.LANCZOS)
    dst = os.path.join(out_dir, f'{item_id}.webp')
    canvas.save(dst, 'WEBP', quality=88, method=6)
    return {
        'id': item_id,
        'entry': {
            'path': f'images/clean/{item_id}.webp',
            'srcHash': src_hash,
            'alpha': round(coverage, 4),
            'model': _model,
            'w': canvas.size[0],
            'h': canvas.size[1],
            'ms': int((time.time() - t0) * 1000),
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', default='u2net')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--ids', default='')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--max-side', type=int, default=800)
    ap.add_argument('--out-dir', default=DEFAULT_CLEAN)
    ap.add_argument('--map', default=DEFAULT_MAP)
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()

    global _model
    _model = args.model
    os.makedirs(args.out_dir, exist_ok=True)
    os.makedirs(os.path.dirname(args.map), exist_ok=True)

    items = json.load(open(INDEX))
    keep = []
    for it in items:
        if not it.get('image'):
            continue
        src = (it.get('galleryImages') or [''])[0]
        if not src:
            src = it.get('image', '')
        local = it.get('image', '')
        if str(local).startswith('/'):
            local = os.path.join(OUT, local.lstrip('/'))
        keep.append((it, src, local))

    if args.ids:
        wanted = {x.strip() for x in args.ids.split(',') if x.strip()}
        keep = [k for k in keep if k[0]['id'] in wanted]
    if args.limit:
        keep = keep[:args.limit]

    old = {}
    if os.path.exists(args.map) and not args.force:
        old = json.load(open(args.map))

    jobs = []
    skipped = 0
    for it, src, local in keep:
        iid = it['id']
        src_hash = hashlib.sha1(str(src).encode()).hexdigest()[:16]
        prev = old.get(iid)
        dst = os.path.join(args.out_dir, f'{iid}.webp')
        if prev and prev.get('srcHash') == src_hash and os.path.exists(dst) and not args.force:
            skipped += 1
            continue
        jobs.append((iid, src, local, src_hash, args.out_dir, args.max_side))

    print(f'items={len(keep)} todo={len(jobs)} skipped={skipped} model={_model} workers={args.workers}', flush=True)
    if not jobs:
        return

    # Warm up / download the model once before forking workers.
    get_session()

    result = dict(old)
    done = 0
    failed = []
    t0 = time.time()
    with ProcessPoolExecutor(
        max_workers=args.workers,
        mp_context=multiprocessing.get_context('spawn'),
        initializer=init_worker,
    ) as pool:
        futures = {pool.submit(process_one, j): j[0] for j in jobs}
        for fut in as_completed(futures):
            iid = futures[fut]
            try:
                rec = fut.result()
                result[iid] = rec['entry']
                done += 1
            except Exception as e:
                failed.append((iid, str(e)[:120]))
            if (done + len(failed)) % 10 == 0:
                json.dump(result, open(args.map, 'w'), ensure_ascii=False, indent=0)
                print(f'  {done + len(failed)}/{len(jobs)} ok={done} fail={len(failed)} {time.time() - t0:.0f}s', flush=True)

    json.dump(result, open(args.map, 'w'), ensure_ascii=False, indent=0)
    print(f'DONE ok={done} fail={len(failed)} total={len(result)} {time.time() - t0:.1f}s', flush=True)
    for iid, err in failed[:20]:
        print('  FAIL', iid, err, flush=True)


if __name__ == '__main__':
    sys.exit(main())

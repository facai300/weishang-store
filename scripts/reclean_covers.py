#!/usr/bin/env python3
"""Re-cut pinned leaf covers at higher resolution with cleaner edges.

For every item in data/leaf_covers.json: fetch its original image, run
rembg with a sharper matting model, trim/feather/scale to 900px and upload
to R2 as covers/leaf/<source>/<id>.webp. Output URL map goes to --out.
"""
import argparse
import gzip
import io
import json
import os
import sys
import tempfile
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (compatible; weishang-store-reclean)'
_SESSION = None


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def json_gz(url):
    raw = fetch(url, timeout=300)
    try:
        return json.loads(gzip.decompress(raw))
    except Exception:
        return json.loads(raw)


def load_plan_items(pin_ids):
    base = 'https://weishang-store.pages.dev'
    manifest = json_gz(f'{base}/catalog/manifest.json')
    asset = (manifest.get('assetBase') or '').rstrip('/')
    plan = json_gz(f'{asset}/builds/{manifest["buildId"]}/plan.json.gz')
    srcs = json.load(open(os.path.join(ROOT, 'data', 'sources.json'), encoding='utf-8'))['sources']
    name_to_id = {x.get('name'): x['id'] for x in srcs}
    found = {}
    for it in plan['items']:
        if it['id'] in pin_ids:
            found[it['id']] = {
                'image': it.get('image') or '',
                'source': name_to_id.get(it.get('source'), 'muzi'),
            }
    return found, asset


def drop_islands(out):
    """Remove tiny detached mask specks (floating logos, dust, stray fragments)."""
    import numpy as np
    from PIL import Image
    w, h = out.size
    a = out.getchannel('A')
    s = 256.0 / max(w, h)
    sw, sh = max(1, int(w * s)), max(1, int(h * s))
    small = a.resize((sw, sh), Image.BILINEAR)
    arr = np.array(small) > 24
    labels = np.zeros(arr.shape, dtype=np.int32)
    cur = 0
    areas = {}
    for y, x in np.argwhere(arr):
        if labels[y, x]:
            continue
        cur += 1
        stack = [(int(y), int(x))]
        labels[y, x] = cur
        area = 0
        while stack:
            cy, cx = stack.pop()
            area += 1
            for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                if 0 <= ny < sh and 0 <= nx < sw and arr[ny, nx] and not labels[ny, nx]:
                    labels[ny, nx] = cur
                    stack.append((ny, nx))
        areas[cur] = area
    if len(areas) > 1:
        biggest = max(areas.values())
        keep = [k for k, v in areas.items() if v >= biggest * 0.08]
        keep_mask = Image.fromarray(
            (np.isin(labels, keep).astype(np.uint8) * 255), 'L').resize((w, h), Image.NEAREST)
        a = Image.composite(a, Image.new('L', (w, h), 0), keep_mask)
        out.putalpha(a)
    return out


def recut(url, max_side, model):
    from PIL import Image, ImageFilter
    from rembg import new_session, remove
    global _SESSION
    if _SESSION is None:
        _SESSION = new_session(model)
    img = Image.open(io.BytesIO(fetch(url))).convert('RGB')
    if max(img.size) > 2000:
        img.thumbnail((2000, 2000), Image.LANCZOS)
    out = remove(img, session=_SESSION, post_process_mask=True)
    if out.mode != 'RGBA':
        out = out.convert('RGBA')
    out = drop_islands(out)
    bbox = out.getchannel('A').getbbox()
    if not bbox:
        raise RuntimeError('empty alpha')
    out = out.crop(bbox)
    # shrink mask a few px, then soften: removes pale fringe from the old cut
    a = out.getchannel('A')
    a = a.filter(ImageFilter.MinFilter(5))
    a = a.filter(ImageFilter.GaussianBlur(1.0))
    out.putalpha(a)
    w, h = out.size
    pad = int(max(w, h) * 0.05)
    canvas = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    canvas.paste(out, (pad, pad), out)
    canvas.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    canvas.save(buf, 'WEBP', quality=92, method=6)
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--covers', default=os.path.join(ROOT, 'data', 'leaf_covers.json'))
    ap.add_argument('--max-side', type=int, default=900)
    ap.add_argument('--model', default='isnet-general-use')
    ap.add_argument('--out', default=os.path.join(ROOT, '.work', 'reclean.json'))
    ap.add_argument('--r2-prefix', default='covers/leaf')
    ap.add_argument('--leaves', default='', help='comma-separated leaf ids to process only')
    ap.add_argument('--no-upload', action='store_true')
    args = ap.parse_args()

    covers = json.load(open(args.covers, encoding='utf-8'))
    if args.leaves:
        want = {x.strip() for x in args.leaves.split(',') if x.strip()}
        covers = {k: v for k, v in covers.items() if k in want}
    items, asset = load_plan_items({v.get('itemId') for v in covers.values()})
    tasks = []
    for lid, pin in covers.items():
        it = items.get(pin.get('itemId')) or {}
        url = it.get('image') or ''
        if not url:
            print(f'::warning::no raw image for {lid}', flush=True)
            continue
        tasks.append((lid, pin['itemId'], url, it.get('source', 'muzi')))
    print(f'pins={len(covers)} matched={len(items)} tasks={len(tasks)} model={args.model}', flush=True)

    out = {}
    ok = fail = 0
    for i, (lid, item_id, url, sid) in enumerate(tasks):
        try:
            data = recut(url, args.max_side, args.model)
        except Exception as e:  # noqa: BLE001
            fail += 1
            print(f'::warning::reclean failed {lid}: {str(e)[:120]}', flush=True)
            continue
        key = f'{args.r2_prefix.rstrip("/")}/{sid}/{item_id}.webp'
        if not args.no_upload:
            from lib import r2
            fd, tmp = tempfile.mkstemp(suffix='.webp')
            os.close(fd)
            with open(tmp, 'wb') as f:
                f.write(data)
            r2.put_file(tmp, key, 'image/webp', 'public,max-age=31536000,immutable')
            os.remove(tmp)
        out[lid] = {'itemId': item_id, 'url': f'{asset}/{key}', 'bytes': len(data)}
        ok += 1
        if (i + 1) % 5 == 0:
            print(f'  {i + 1}/{len(tasks)} ok={ok} fail={fail}', flush=True)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'RECLEAN ok={ok} fail={fail} out={args.out}', flush=True)
    return 0 if fail == 0 else 1


if __name__ == '__main__':
    sys.exit(main())

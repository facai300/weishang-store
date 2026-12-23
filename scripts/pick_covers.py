#!/usr/bin/env python3
"""Build candidate cover sheets per leaf so a human can pick one image.

For each target leaf (data/leaf_cover_rules.json) it scans every member,
drops bad titles, scores flagship keywords, keeps the top N and renders
contact-sheet PNGs (one row per leaf, numbered thumbnails).
"""
import argparse
import gzip
import io
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.classify import is_non_product  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.path.join(ROOT, 'data', 'leaf_cover_rules.json')
SOURCES = os.path.join(ROOT, 'data', 'sources.json')
BAD_EXTRA = re.compile(r'直播|视频|截图|聊天|发货|物流|实拍|尺码|码数|表格|下单|组合图|二维码|现货发', re.I)


def _opener():
    proxy = os.environ.get('HTTPS_PROXY') or ''
    if proxy:
        return urllib.request.build_opener(urllib.request.ProxyHandler({'https': proxy, 'http': proxy}))
    return urllib.request.build_opener()


def http_get(url, timeout=60, retries=4):
    import time
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    for i in range(retries):
        try:
            return _opener().open(req, timeout=timeout).read()
        except Exception:  # noqa: BLE001
            time.sleep(1.5 * (i + 1))
    return None


def http_json(url):
    raw = http_get(url, timeout=300)
    if raw is None:
        raise RuntimeError(f'cannot fetch {url}')
    try:
        return json.loads(gzip.decompress(raw))
    except Exception:
        return json.loads(raw)


def load_plan_items(base, want):
    """Fast path for CI: read the build's plan.json.gz straight from R2."""
    manifest = http_json(f'{base}/catalog/manifest.json')
    build = manifest['buildId']
    asset = (manifest.get('assetBase') or '').rstrip('/')
    print(f'loading plan for build {build} ...', flush=True)
    plan = http_json(f'{asset}/builds/{build}/plan.json.gz')
    srcs = json.load(open(SOURCES, encoding='utf-8'))['sources']
    name_to_id = {x.get('name'): x['id'] for x in srcs}
    out = {}
    for it in plan['items']:
        sid = name_to_id.get(it.get('source'), 'muzi')
        cover = f'{asset}/covers/{sid}/{it["id"]}.webp'
        for lid in it.get('leaves') or [it.get('leaf')]:
            if lid in want:
                out.setdefault(lid, []).append({
                    'id': it['id'], 'title': it.get('title') or '', 'ts': it.get('ts') or 0,
                    'cover': cover, 'brand': it.get('brand') or ''})
    return out


def load_leaf_items(base, want):
    """Read the live catalog's leaf chunks for the wanted leaves."""
    from concurrent.futures import ThreadPoolExecutor
    manifest = http_json(f'{base}/catalog/manifest.json')
    leaves = {l['id']: l for s in manifest['sections'] for l in s['leaves']}
    out, jobs = {}, []
    for lid in want:
        leaf = leaves.get(lid)
        if not leaf:
            out[lid] = []
            continue
        for path in leaf['chunks']:
            jobs.append((lid, path))

    def fetch(job):
        lid, path = job
        raw = http_get(f'{base}/{path}', timeout=60)
        if raw is None:
            print(f'  skip chunk {path}', flush=True)
            return lid, []
        d = json.loads(raw)
        return lid, d.get('items', d)

    with ThreadPoolExecutor(max_workers=8) as ex:
        for lid, rows in ex.map(fetch, jobs):
            for row in rows:
                out.setdefault(lid, []).append({
                    'id': row['i'], 'title': row.get('t') or '', 'ts': row.get('ts') or 0,
                    'cover': row.get('m') or '', 'brand': row.get('b') or ''})
    print(f'loaded {sum(len(v) for v in out.values())} items for {len(out)} leaves', flush=True)
    return out


def score_item(it, keywords):
    tl = (it.get('title') or '').lower()
    s = 0.0
    for idx, kw in enumerate(keywords):
        if kw.lower() in tl:
            s += max(4.0, 12.0 - idx * 2)
    imgs = it.get('images') or []
    if len(imgs) >= 3:
        s += 2
    elif len(imgs) == 2:
        s += 1
    if len(it.get('title') or '') < 6:
        s -= 3
    if BAD_EXTRA.search(it.get('title') or ''):
        s -= 8
    return s


def render_sheet(rows, path, thumb=170):
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image, ImageDraw, ImageFont
    urls = [c['cover'] for r in rows for c in r['cands']]

    def dl(u):
        return http_get(u, timeout=20) if u else None

    with ThreadPoolExecutor(max_workers=12) as ex:
        blobs = dict(zip(urls, ex.map(dl, urls)))
    try:
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 15)
        font_s = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 11)
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()
        font_s = font
    label_w = 170
    cols = max(len(r['cands']) for r in rows)
    W = label_w + cols * (thumb + 12) + 12
    row_h = thumb + 16
    H = row_h * len(rows) + 12
    sheet = Image.new('RGB', (W, H), 'white')
    d = ImageDraw.Draw(sheet)
    for ri, row in enumerate(rows):
        y = ri * row_h + 8
        d.text((8, y + thumb // 2 - 10), row['leaf'], fill='black', font=font)
        for ci, c in enumerate(row['cands']):
            x = label_w + ci * (thumb + 12)
            data = blobs.get(c['cover'])
            if data:
                try:
                    im = Image.open(io.BytesIO(data)).convert('RGBA')
                    im.thumbnail((thumb, thumb))
                    bg = Image.new('RGBA', (thumb, thumb), (255, 255, 255, 255))
                    bg.alpha_composite(im, ((thumb - im.width) // 2, (thumb - im.height) // 2))
                    sheet.paste(bg.convert('RGB'), (x, y))
                except Exception:  # noqa: BLE001
                    pass
            d.rectangle([x, y, x + thumb, y + thumb], outline=(230, 230, 230))
            d.text((x + 4, y + 3), str(c['n']), fill=(220, 40, 40), font=font)
            d.text((x + 4, y + thumb - 14), c['title'][:24], fill=(120, 120, 120), font=font_s)
    sheet.save(path)
    return path


def render_result(covers_path, out_path, meta_path, thumb=210):
    from PIL import Image, ImageDraw, ImageFont
    covers = json.load(open(covers_path, encoding='utf-8'))
    try:
        names = json.load(open(meta_path, encoding='utf-8')) if meta_path else {}
    except Exception:  # noqa: BLE001
        names = {}
    try:
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 14)
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()
    cols = 5
    cell_w, cell_h = thumb + 20, thumb + 46
    rows = (len(covers) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * cell_w + 10, rows * cell_h + 10), 'white')
    d = ImageDraw.Draw(sheet)
    for i, (lid, info) in enumerate(covers.items()):
        x = 10 + (i % cols) * cell_w
        y = 10 + (i // cols) * cell_h
        data = http_get(info.get('cover') or '', timeout=25)
        if data:
            try:
                im = Image.open(io.BytesIO(data)).convert('RGBA')
                im.thumbnail((thumb, thumb))
                bg = Image.new('RGBA', (thumb, thumb), (255, 255, 255, 255))
                bg.alpha_composite(im, ((thumb - im.width) // 2, (thumb - im.height) // 2))
                sheet.paste(bg.convert('RGB'), (x, y))
            except Exception:  # noqa: BLE001
                pass
        d.rectangle([x, y, x + thumb, y + thumb], outline=(230, 230, 230))
        d.text((x + 2, y + thumb + 2), names.get(lid, lid)[:28], fill='black', font=font)
        d.text((x + 2, y + thumb + 20), (info.get('title') or '')[:28], fill=(120, 120, 120), font=font)
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    sheet.save(out_path)
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--plan', action='store_true', help='read plan.json.gz from R2 instead of chunks')
    ap.add_argument('--render-result', default='')
    ap.add_argument('--result-out', default='/tmp/leaf_covers_result.png')
    ap.add_argument('--names', default='')
    ap.add_argument('--base', default='https://weishang-store.pages.dev')
    ap.add_argument('--top', type=int, default=6)
    ap.add_argument('--pages', type=int, default=4)
    ap.add_argument('--out', default=os.path.join(ROOT, 'data', 'leaf_cover_candidates.json'))
    ap.add_argument('--sheet-dir', default='/tmp')
    args = ap.parse_args()

    if args.render_result:
        print(render_result(args.render_result, args.result_out, args.names))
        return 0
    base = args.base.rstrip('/')
    rules = json.load(open(RULES, encoding='utf-8'))
    if args.plan:
        members = load_plan_items(base, set(rules))
        print(f'loaded {sum(len(v) for v in members.values())} items from plan', flush=True)
    else:
        members = load_leaf_items(base, list(rules))
    out = {}
    for lid, keywords in rules.items():
        ms = members.get(lid) or []
        cands = []
        for m in ms:
            t = m.get('title') or ''
            if is_non_product(t) or BAD_EXTRA.search(t):
                continue
            cands.append((score_item(m, keywords), m))
        cands.sort(key=lambda x: (-x[0], -(x[1].get('ts') or 0)))
        picked = []
        for _sc, m in cands[:max(1, args.top)]:
            picked.append({'n': len(picked) + 1, 'itemId': m['id'],
                           'title': (m.get('title') or '')[:120], 'cover': m.get('cover') or ''})
        out[lid] = picked
        print(f'  {lid}: {len(picked)} candidates', flush=True)

    json.dump(out, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    ids = list(rules)
    os.makedirs(args.sheet_dir, exist_ok=True)
    per = max(1, (len(ids) + args.pages - 1) // args.pages)
    pages = []
    for p in range(0, len(ids), per):
        chunk = ids[p:p + per]
        rows = [{'leaf': lid, 'cands': out.get(lid) or []} for lid in chunk]
        path = os.path.join(args.sheet_dir, f'cover_candidates_{p // per + 1}.png')
        render_sheet(rows, path)
        pages.append(path)
        print('  sheet', path, flush=True)
    print(f'CANDIDATES leaves={len(out)} pages={len(pages)} out={args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

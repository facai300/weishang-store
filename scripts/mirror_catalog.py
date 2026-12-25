#!/usr/bin/env python3
"""Mirror a deployed site's static catalog and patch leaf covers from JSON.

Runs inside GitHub Actions: downloads the catalog files already served by a
Cloudflare Pages deployment into public/catalog, then rewrites the leaf
cover fields in manifest.json from data/leaf_covers.json. Used by the
covers-deploy workflow so a cover change does not need a full catalog sync.
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXED_FILES = ['feed.json', 'search-lite.json', 'brands.json', 'index-meta.json']
UA = 'Mozilla/5.0 (compatible; weishang-store-mirror)'


def fetch(url, retries=4, timeout=60):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': UA, 'Cache-Control': 'no-cache'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f'cannot fetch {url}: {last}')


def local_path(out, catalog_rel):
    rel = catalog_rel[len('catalog/'):] if catalog_rel.startswith('catalog/') else catalog_rel
    return os.path.join(out, rel.lstrip('/'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', required=True, help='site whose catalog should be mirrored')
    ap.add_argument('--out', default=os.path.join(ROOT, 'public', 'catalog'))
    ap.add_argument('--covers', default=os.path.join(ROOT, 'data', 'leaf_covers.json'))
    ap.add_argument('--workers', type=int, default=24)
    args = ap.parse_args()
    base = args.base.rstrip('/')

    manifest = json.loads(fetch(f'{base}/catalog/manifest.json'))
    leaves = [l for s in manifest.get('sections', []) for l in s.get('leaves', [])]
    chunk_paths = []
    seen = set()
    for leaf in leaves:
        for path in leaf.get('chunks') or []:
            if path not in seen:
                seen.add(path)
                chunk_paths.append(path)
    print(f'mirror build={manifest.get("buildId")} leaves={len(leaves)} '
          f'chunks={len(chunk_paths)} fixed={len(FIXED_FILES)}', flush=True)

    os.makedirs(os.path.join(args.out, 'leaves'), exist_ok=True)

    jobs = [(f'catalog/{p}', f'{base}/catalog/{p}') for p in FIXED_FILES]
    jobs += [(p, f'{base}/{p}') for p in chunk_paths]
    failed = []

    def dl(job):
        rel, url = job
        try:
            return rel, fetch(url), None
        except Exception as e:  # noqa: BLE001
            return rel, None, str(e)[:160]

    done = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for rel, data, err in ex.map(dl, jobs, chunksize=4):
            if err or data is None:
                failed.append((rel, err))
                continue
            dst = local_path(args.out, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, 'wb') as f:
                f.write(data)
            done += 1
            if done % 200 == 0:
                print(f'  mirrored {done}/{len(jobs)}', flush=True)

    if failed:
        for rel, err in failed[:10]:
            print(f'::error::mirror failed {rel}: {err}', flush=True)
        print(f'MIRROR FAILED {len(failed)}/{len(jobs)}', flush=True)
        return 1

    covers = {}
    if os.path.exists(args.covers):
        covers = json.load(open(args.covers, encoding='utf-8'))
    patched = 0
    leaf_ids = {l.get('id') for l in leaves}
    for leaf in leaves:
        lid = leaf.get('id')
        pin = covers.get(lid) or {}
        item_id = pin.get('itemId')
        cover = pin.get('cover')
        if not item_id or not cover:
            continue
        leaf['cover'] = cover
        leaf['coverItemId'] = item_id
        leaf.pop('coverClean', None)
        patched += 1
    missing = sorted(set(covers) - leaf_ids)
    if missing:
        print(f'::warning::covers for unknown leaves: {missing}', flush=True)

    with open(os.path.join(args.out, 'manifest.json'), 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, separators=(',', ':'))
    print(f'MIRROR OK files={done + 1} patched={patched} build={manifest.get("buildId")}',
          flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())

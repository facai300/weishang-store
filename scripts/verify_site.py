#!/usr/bin/env python3
"""Post-deploy smoke test: manifest, R2 shards with CORS, proxy health."""
import argparse
import json
import sys
import urllib.request

UA = 'Mozilla/5.0 (compatible; weishang-store-verify)'


def get(url, headers=None):
    req = urllib.request.Request(url, headers={'User-Agent': UA, **(headers or {})})
    return urllib.request.urlopen(req, timeout=60)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-url', default='https://weishang-store.pages.dev')
    ap.add_argument('--expect-min-items', type=int, default=0)
    ap.add_argument('--check-proxy', action='store_true')
    ap.add_argument('--proxy-album', default='_dFytGXX6koo-d7WOM1mhUFsiF_M0LmkSoCA-ozA')
    args = ap.parse_args()
    failures = []

    try:
        with get(f'{args.base_url}/catalog/manifest.json') as r:
            manifest = json.load(r)
        total = manifest.get('store', {}).get('totalItems', 0)
        print(f'VERIFY manifest items={total} sections={len(manifest.get("sections", []))}')
        if args.expect_min_items and total < args.expect_min_items:
            failures.append(f'totalItems {total} < {args.expect_min_items}')
    except Exception as e:  # noqa: BLE001
        failures.append(f'manifest: {e}')
        print('FAIL manifest', e)
        return 1

    base = (manifest.get('assetBase') or '').rstrip('/')
    build = manifest.get('buildId')
    if base and build:
        for kind, shard in (('products', '00'), ('search', '00')):
            url = f'{base}/catalog/v/{build}/{kind}/{shard}.json.gz'
            try:
                req = urllib.request.Request(url, headers={
                    'User-Agent': UA, 'Origin': args.base_url,
                    'Accept-Encoding': 'identity'})
                with urllib.request.urlopen(req, timeout=60) as r:
                    acao = r.headers.get('Access-Control-Allow-Origin')
                    body = r.read(200)
                print(f'VERIFY {kind} {r.status} cors={acao}')
                if not acao:
                    failures.append(f'{kind} shard missing CORS header')
                if r.status != 200 or not body:
                    failures.append(f'{kind} shard empty')
            except Exception as e:  # noqa: BLE001
                failures.append(f'{kind} shard: {e}')
    else:
        failures.append('manifest has no assetBase/buildId')

    if args.check_proxy:
        try:
            with get(f'{args.base_url}/szw2-x7k2m9?album={args.proxy_album}&op=tags') as r:
                j = json.load(r)
            code = j.get('errcode', 0)
            print(f'VERIFY proxy errcode={code} tags={len(((j.get("result") or {}).get("allTags")) or [])}')
            if code not in (0, '0', None):
                failures.append(f'proxy errcode {code}')
        except Exception as e:  # noqa: BLE001
            failures.append(f'proxy: {e}')

    for f in failures:
        print('FAIL', f)
    print(f'VERIFY failures={len(failures)}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())

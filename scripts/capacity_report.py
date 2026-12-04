#!/usr/bin/env python3
"""Estimate R2 cover storage for the full catalog."""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREE = 10 * 1024 ** 3  # R2 free tier


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--avg-bytes', type=int, default=26000)
    ap.add_argument('--free-gb', type=float, default=10.0)
    args = ap.parse_args()

    sources = json.load(open(os.path.join(ROOT, 'data', 'sources.json')))['sources']
    manifest_path = os.path.join(ROOT, 'public', 'catalog', 'manifest.json')
    published = None
    if os.path.exists(manifest_path):
        published = json.load(open(manifest_path))['store']['totalItems']

    expected = sum(s.get('expectedCount', 0) for s in sources)
    free = args.free_gb * 1024 ** 3
    avg = args.avg_bytes
    print(f"sources={len(sources)} expected_items={expected} published_items={published}")
    for s in sources:
        n = s.get('expectedCount', 0)
        print(f"  {s['id']:<8} {s['name']:<8} expected={n:>7}  est={n*avg/1024**3:6.2f}GB")
    for label, n in [('full expected', expected), ('currently published', published or 0)]:
        est = n * avg / 1024 ** 3
        print(f"{label}: {n} items, avg={avg/1024:.1f}KB -> {est:.2f}GB, "
              f"free={args.free_gb:.1f}GB, headroom={args.free_gb-est:.2f}GB")
    est = expected * avg / 1024 ** 3
    if est > args.free_gb * 0.9:
        print('WARN: estimated usage is over 90% of free R2. Options: 400px/quality 82, '
              'cap published items per leaf, or clean only published Top5000.')
    for kb in (20, 24, 26, 28, 30, 32):
        print(f"  at {kb}KB/item: {expected*kb*1024/1024**3:.2f}GB")


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Build web-facing shards: product lookup shards, home feed, lite search index."""
import argparse
import hashlib
import json
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = os.path.join(ROOT, 'public')
CAT = os.path.join(PUBLIC, 'catalog')
SHARDS = os.path.join(CAT, 'products')
SHARD_COUNT = 256
FEED_SIZE = 200


def fnv1a(s):
    h = 2166136261
    for b in s.encode('utf-8'):
        h ^= b
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def shard_of(item_id):
    return f"{fnv1a(str(item_id)) % SHARD_COUNT:02x}"


def lite(item):
    return {
        'i': item['id'],
        't': item.get('titleShort') or item.get('title', '')[:80],
        'b': item.get('brand', ''),
        'l': item.get('leafName', ''),
        'm': item.get('cleanImage') or item.get('image', ''),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--feed-size', type=int, default=FEED_SIZE)
    ap.add_argument('--search-limit', type=int, default=50000)
    args = ap.parse_args()

    items = json.load(open(os.path.join(CAT, 'search-index.json')))
    if os.path.isdir(SHARDS):
        shutil.rmtree(SHARDS)
    os.makedirs(SHARDS)

    buckets = {}
    for it in items:
        buckets.setdefault(shard_of(it['id']), []).append(it)
    for prefix, bucket in buckets.items():
        json.dump(bucket, open(os.path.join(SHARDS, f'{prefix}.json'), 'w'), ensure_ascii=False)

    recent = sorted(items, key=lambda x: -(x.get('ts') or 0))
    feed = recent[:args.feed_size]
    search = recent[:args.search_limit]
    json.dump(feed, open(os.path.join(CAT, 'feed.json'), 'w'), ensure_ascii=False)
    json.dump([lite(x) for x in search], open(os.path.join(CAT, 'search-lite.json'), 'w'), ensure_ascii=False)
    meta = {
        'items': len(items),
        'feed': len(feed),
        'search': len(search),
        'shards': len(buckets),
        'shardCount': SHARD_COUNT,
        'generatedAt': __import__('datetime').datetime.utcnow().isoformat() + 'Z',
    }
    json.dump(meta, open(os.path.join(CAT, 'index-meta.json'), 'w'), ensure_ascii=False, indent=1)
    print(f"WEBINDEX items={len(items)} shards={len(buckets)} feed={len(feed)}")


if __name__ == '__main__':
    main()

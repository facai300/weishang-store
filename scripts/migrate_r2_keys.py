#!/usr/bin/env python3
"""Copy legacy covers/<id>.webp to covers/<source>/<id>.webp (idempotent)."""
import argparse, json, os, sys
from collections import Counter
import boto3
import requests
from botocore.exceptions import ClientError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_MAP = {'木子': 'muzi', '太子男装': 'taizi', '腰带货源': 'belts'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--catalog', default='https://poc.weishang-store.pages.dev/catalog/search-index.json')
    args = ap.parse_args()
    local = os.path.join(ROOT, 'public', 'catalog', 'search-index.json')
    if os.path.exists(local):
        items = json.load(open(local))
    else:
        r = requests.get(args.catalog, headers={'User-Agent': 'Mozilla/5.0'}, timeout=60)
        r.raise_for_status()
        items = r.json()
    bucket = os.environ['R2_BUCKET']
    s3 = boto3.client('s3', endpoint_url=os.environ['R2_ENDPOINT'],
                      aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'],
                      aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'], region_name='auto')
    stats = Counter()
    for it in items:
        sid = SRC_MAP.get(it.get('source'))
        if not sid:
            stats['unknown_source'] += 1
            continue
        old = f'covers/{it["id"]}.webp'
        new = f'covers/{sid}/{it["id"]}.webp'
        try:
            s3.head_object(Bucket=bucket, Key=old)
        except ClientError:
            stats['old_missing'] += 1
            continue
        try:
            s3.head_object(Bucket=bucket, Key=new)
            stats['new_exists'] += 1
            continue
        except ClientError:
            pass
        if args.dry_run:
            stats['would_copy'] += 1
            continue
        s3.copy_object(Bucket=bucket, Key=new, CopySource={'Bucket': bucket, 'Key': old})
        stats['copied'] += 1
        if stats['copied'] % 100 == 0:
            print(f"  copied={stats['copied']}", flush=True)
    print('MIGRATE', dict(stats), flush=True)


if __name__ == '__main__':
    main()

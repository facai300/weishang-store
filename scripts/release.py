#!/usr/bin/env python3
"""Save or restore the last good Pages catalog in R2."""
import argparse
import io
import json
import os
import shutil
import sys
import tarfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import r2  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LATEST = 'releases/latest.json'


def save(catalog, build_id):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tar:
        tar.add(catalog, arcname='catalog')
    key = f'releases/{build_id}/catalog.tar.gz'
    r2.put_bytes(key, buf.getvalue(), 'application/gzip')
    manifest = json.load(open(os.path.join(catalog, 'manifest.json'), encoding='utf-8'))
    payload = {'buildId': build_id, 'key': key,
               'totalItems': manifest.get('store', {}).get('totalItems', 0),
               'generatedAt': __import__('datetime').datetime.now(
                   __import__('datetime').UTC).isoformat().replace('+00:00', 'Z')}
    r2.put_json_gz(LATEST, payload)
    print('RELEASE saved', key, payload['totalItems'])
    return 0


def restore(dest):
    if not r2.exists(LATEST):
        print('RELEASE none')
        return 1
    latest = r2.get_json_gz(LATEST)
    data = r2.get_bytes(latest['key'])
    tmp = os.path.join('/tmp', 'release-restore')
    if os.path.isdir(tmp):
        shutil.rmtree(tmp)
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as tar:
        tar.extractall(tmp)
    src = os.path.join(tmp, 'catalog')
    if not os.path.isdir(src):
        print('RELEASE bad archive')
        return 1
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copytree(src, dest)
    print('RELEASE restored', latest['buildId'], latest.get('totalItems'))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--save', action='store_true')
    ap.add_argument('--restore', action='store_true')
    ap.add_argument('--catalog', default=os.path.join(ROOT, 'public', 'catalog'))
    ap.add_argument('--build-id', default=os.environ.get('GITHUB_RUN_ID', 'local'))
    args = ap.parse_args()
    if args.save:
        return save(args.catalog, args.build_id)
    if args.restore:
        return restore(args.catalog)
    print('nothing to do')
    return 0


if __name__ == '__main__':
    sys.exit(main())

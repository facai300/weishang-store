#!/usr/bin/env python3
"""Validate a generated catalog: duplicates, caps, chunks, images, totals."""
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = os.path.join(ROOT, 'public')
CAT = os.path.join(PUBLIC, 'catalog')
CAP = 5000


def main():
    manifest = json.load(open(os.path.join(CAT, 'manifest.json')))
    search = json.load(open(os.path.join(CAT, 'search-index.json')))
    errors = []
    warnings = []

    if manifest['store']['totalItems'] != len(search):
        errors.append(f"store.totalItems={manifest['store']['totalItems']} != search={len(search)}")
    ids = [x['id'] for x in search]
    if len(ids) != len(set(ids)):
        errors.append(f"duplicate search ids: {len(ids) - len(set(ids))}")

    leaf_ids = set()
    item_locations = Counter()
    missing_clean = 0
    total_leaf_items = 0
    for sec in manifest.get('sections', []):
        for leaf in sec.get('leaves', []):
            if leaf['id'] in leaf_ids:
                errors.append(f"duplicate leaf id {leaf['id']}")
            leaf_ids.add(leaf['id'])
            if leaf['count'] > CAP:
                errors.append(f"leaf over cap {leaf['id']} {leaf['count']}")
            count = 0
            for rel in leaf.get('chunks', []):
                p = os.path.join(PUBLIC, rel)
                if not os.path.exists(p):
                    errors.append(f"missing chunk {rel}")
                    continue
                for it in json.load(open(p))['items']:
                    count += 1
                    total_leaf_items += 1
                    iid = it.get('id') or it.get('i')
                    if not iid:
                        errors.append(f'missing item id in {rel}')
                        continue
                    item_locations[iid] += 1
                    if not (it.get('cleanImage') or it.get('m')):
                        missing_clean += 1
            if count != leaf['count']:
                errors.append(f"leaf count mismatch {leaf['id']} manifest={leaf['count']} chunks={count}")

    dup_items = sum(1 for v in item_locations.values() if v > 1)
    if dup_items:
        warnings.append(f"items with multiple leaf memberships (expected for multi-tag items): {dup_items}")
    if missing_clean:
        warnings.append(f"items without cleanImage: {missing_clean}")

    print(f"items={len(search)} leaves={len(leaf_ids)} leaf_items={total_leaf_items} "
          f"clean_missing={missing_clean} multi_leaf={dup_items}")
    for w in warnings:
        print('WARN', w)
    for e in errors:
        print('ERROR', e)
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Normalize a merged catalog: canonical brand leaves, dedupe, sort, 5000 cap."""
import argparse
import json
import os
import re
import shutil
from collections import Counter, defaultdict

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.brands import load_registry

TYPE_ORDER = ['Down Jacket', 'Jacket', 'Hoodie', 'Sweater', 'Shirt', 'T-Shirt', 'Polo', 'Jeans', 'Pants', 'Shorts', 'Suit', 'Waistcoat', 'Windbreaker', 'Women', 'Kids', 'Other Clothing']
TYPE_INDEX = {name: i for i, name in enumerate(TYPE_ORDER)}

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = os.path.join(ROOT, 'public')
CAT = os.path.join(PUBLIC, 'catalog')
BRANDS = os.path.join(ROOT, 'data', 'brands.json')
CHUNK = 50
CAP = 5000


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'other'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cap', type=int, default=CAP)
    args = ap.parse_args()

    aliases = {k.lower(): v for k, v in json.load(open(BRANDS))['aliases'].items()}
    reg = load_registry()

    def canon(name):
        return aliases.get(name.strip().lower(), name.strip())

    def canon_brand(name):
        return reg.canonical(name or '') or (name or '').strip()

    manifest = json.load(open(os.path.join(CAT, 'manifest.json')))
    leaves_dir = os.path.join(CAT, 'leaves')
    tmp_dir = os.path.join(CAT, 'leaves_new')
    if os.path.isdir(tmp_dir):
        shutil.rmtree(tmp_dir)
    os.makedirs(tmp_dir)

    merged_sections = []
    merged_count = 0
    capped = []
    all_items = {}
    for sec in manifest.get('sections', []):
        grouped = {}
        for leaf in sec.get('leaves', []):
            name = canon(leaf['name'])
            g = grouped.setdefault(name, {'items': [], 'name': name})
            for rel in leaf.get('chunks', []):
                try:
                    g['items'].extend(json.load(open(os.path.join(PUBLIC, rel)))['items'])
                except FileNotFoundError:
                    print('missing chunk', rel)
            merged_count += 1

        new_leaves = []
        for name, g in grouped.items():
            seen = {}
            for it in g['items']:
                seen.setdefault(it['id'], it)
            items = list(seen.values())
            for it in items:
                it['brand'] = canon_brand(it.get('brand'))
            items.sort(key=lambda x: (-(x.get('ts') or 0), -(len(x.get('images') or [])), str(x['id'])))
            if len(items) > args.cap:
                capped.append((sec['id'], name, len(items)))
                items = items[:args.cap]
            leaf_id = f"{sec['id']}-{slug(name)}"
            chunks = []
            for n in range(0, len(items), CHUNK):
                fname = f'{leaf_id}-{n // CHUNK:03d}.json'
                json.dump({'items': items[n:n + CHUNK]}, open(os.path.join(tmp_dir, fname), 'w'), ensure_ascii=False)
                chunks.append(f'catalog/leaves/{fname}')
            for it in items:
                all_items.setdefault(it['id'], it)
            brand_counts = Counter(canon_brand(it.get('brand')) for it in items if it.get('brand') and it.get('brand').strip().lower() != name.strip().lower())
            new_leaves.append({
                'id': leaf_id,
                'name': name,
                'count': len(items),
                'cover': items[0]['image'] if items else '',
                'coverClean': items[0].get('cleanImage', '') if items else '',
                'chunks': chunks,
                'brands': [{'name': k, 'count': v} for k, v in brand_counts.most_common()],
            })
        if sec['id'] == 'clothing':
            new_leaves.sort(key=lambda x: (TYPE_INDEX.get(x['name'], 99), -x['count']))
        else:
            new_leaves.sort(key=lambda x: -x['count'])
        if new_leaves:
            merged_sections.append({'id': sec['id'], 'name': sec['name'], 'leaves': new_leaves})

    if os.path.isdir(leaves_dir):
        shutil.rmtree(leaves_dir)
    os.rename(tmp_dir, leaves_dir)
    manifest['sections'] = merged_sections
    manifest['store']['totalItems'] = len(all_items)
    src = defaultdict(int)
    for it in all_items.values():
        src[it.get('source') or 'unknown'] += 1
    manifest['sources'] = [{'name': k, 'count': v} for k, v in sorted(src.items(), key=lambda x: -x[1])]
    json.dump(manifest, open(os.path.join(CAT, 'manifest.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(list(all_items.values()), open(os.path.join(CAT, 'search-index.json'), 'w'), ensure_ascii=False)
    print(f"NORMALIZED items={len(all_items)} sections={len(merged_sections)} "
          f"leaves={sum(len(s['leaves']) for s in merged_sections)} merged_from={merged_count}")
    if capped:
        print('CAPPED', capped)


if __name__ == '__main__':
    main()

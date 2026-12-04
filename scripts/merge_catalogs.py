#!/usr/bin/env python3
"""Merge a fragment catalog (source2) into the main catalog."""
import argparse
import json
import os
import shutil


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--public', default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'public'))
    ap.add_argument('--main', default='catalog')
    ap.add_argument('--fragment', default='catalog-src2')
    args = ap.parse_args()

    main_dir = os.path.join(args.public, args.main)
    frag_dir = os.path.join(args.public, args.fragment)
    main_manifest = json.load(open(os.path.join(main_dir, 'manifest.json')))
    frag_manifest = json.load(open(os.path.join(frag_dir, 'manifest.json')))
    main_items = json.load(open(os.path.join(main_dir, 'search-index.json')))
    frag_items = json.load(open(os.path.join(frag_dir, 'search-index.json')))

    os.makedirs(os.path.join(main_dir, 'leaves'), exist_ok=True)
    main_by_id = {s['id']: s for s in main_manifest.get('sections', [])}
    for sec in frag_manifest.get('sections', []):
        for leaf in sec.get('leaves', []):
            new_chunks = []
            for rel in leaf.get('chunks', []):
                src = os.path.join(args.public, rel)
                name = os.path.basename(rel)
                dst_rel = f"catalog/leaves/{name}"
                dst = os.path.join(args.public, dst_rel)
                shutil.copyfile(src, dst)
                new_chunks.append(dst_rel)
            leaf['chunks'] = new_chunks
        target = main_by_id.get(sec['id'])
        if target:
            target.setdefault('leaves', []).extend(sec.get('leaves', []))
        else:
            main_manifest.setdefault('sections', []).append(sec)
            main_by_id[sec['id']] = sec

    merged = {x['id']: x for x in main_items}
    for x in frag_items:
        merged.setdefault(x['id'], x)
    main_manifest['store']['totalItems'] = len(merged)
    sources = {s['name']: s['count'] for s in main_manifest.get('sources', [])}
    for s in frag_manifest.get('sources', []):
        sources[s['name']] = sources.get(s['name'], 0) + s['count']
    main_manifest['sources'] = [{'name': k, 'count': v} for k, v in sources.items()]

    json.dump(main_manifest, open(os.path.join(main_dir, 'manifest.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump(list(merged.values()), open(os.path.join(main_dir, 'search-index.json'), 'w'), ensure_ascii=False)
    print(f"MERGED items={len(merged)} sections={len(main_manifest['sections'])} "
          f"leaves={sum(len(s['leaves']) for s in main_manifest['sections'])}", flush=True)


if __name__ == '__main__':
    main()

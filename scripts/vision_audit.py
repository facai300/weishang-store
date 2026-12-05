#!/usr/bin/env python3
"""Sample cached GLM judgments and join them back to the source items.

Prints a markdown table so a run's step summary (or the terminal) shows
what the vision model actually returned for real listings.
"""
import argparse
import hashlib
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import glm  # noqa: E402
from lib import r2  # noqa: E402
from lib import vision_candidates  # noqa: E402
from lib.brands import load_registry  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sample', type=int, default=60)
    ap.add_argument('--work-dir', default=os.path.join(ROOT, '.work'))
    ap.add_argument('--sources', default='muzi')
    ap.add_argument('--seed', type=int, default=7)
    args = ap.parse_args()

    cfg = glm.config()
    prefix = cfg.get('cachePrefix', 'vision/v1') + '/'
    keys = list(r2.list_prefix(prefix))
    print(f'CACHE objects={len(keys)} under {prefix}', flush=True)
    if not keys:
        return 0
    random.seed(args.seed)
    pick = random.sample(keys, min(args.sample, len(keys)))

    src_cfg = {s['id']: s for s in json.load(open(os.path.join(ROOT, 'data', 'sources.json'),
                                                  encoding='utf-8'))['sources']}
    by_hash = {}
    for sid in [x.strip() for x in args.sources.split(',') if x.strip()]:
        items, tags = vision_candidates.load_raw(sid, args.work_dir)
        tag_meta = {t['tagId']: t for t in tags} if tags else {}
        for it in items:
            url = vision_candidates._hd((it.get('imgs') or [''])[0])
            if not url:
                continue
            h = hashlib.sha1((url + '|' + cfg.get('promptVersion', 'v1')).encode()).hexdigest()
            tnames = [(tag_meta.get(t) or {}).get('tagName') or ''
                      for t in (it.get('tagIds') or [])]
            by_hash[h] = (it.get('id'), it.get('title') or '', [t for t in tnames if t])
        print(f'  {sid}: items={len(items)}', flush=True)

    reg = load_registry()
    rows, stats = [], {'n': 0, 'no_brand': 0, 'registry': 0, 'miss': 0, 'sections': {}}
    for key, _size in pick:
        h = os.path.basename(key).split('.')[0]
        try:
            val = r2.get_json_gz(key)
        except Exception:  # noqa: BLE001
            continue
        item = by_hash.get(h)
        if not item and val.get('image'):
            ih = hashlib.sha1((vision_candidates._hd(val['image']) + '|' +
                               cfg.get('promptVersion', 'v1')).encode()).hexdigest()
            item = by_hash.get(ih)
        stats['n'] += 1
        stats['sections'][val.get('section') or '-'] = stats['sections'].get(
            val.get('section') or '-', 0) + 1
        brand = (val.get('brand') or '').strip()
        canon = reg.canonical(brand) if brand and brand.lower() != 'other' else ''
        if not canon:
            stats['no_brand'] += 1
        else:
            stats['registry'] += 1
        if not item:
            stats['miss'] += 1
        title = (item[1] if item else '(未匹配到商品)')[:46].replace('|', '/')
        tags = '/'.join(item[2][:2]) if item else '-'
        rows.append('| {} | {} | {} | {} | {} | {:.2f} |'.format(
            title, tags[:26], val.get('section') or '-', val.get('type') or '-',
            brand or '-', float(val.get('confidence') or 0)))

    print('\n| 标题 | 标签 | 预测大类 | 预测类型 | 预测品牌 | 置信 |')
    print('|---|---|---|---|---|---|')
    for r in rows:
        print(r)
    print(f"\nSUMMARY n={stats['n']} matched={stats['n'] - stats['miss']} "
          f"brand_in_registry={stats['registry']} brand_other_or_unknown={stats['no_brand']} "
          f"sections={stats['sections']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Inventory the brands that actually exist in the sources.

Phase 0 of the brand pipeline: compare seller tags (muzi, ground truth) and
title head tokens (taizi / belts) against data/brands.json, and report every
brand that is missing from the registry.

Usage:
  python3 scripts/brand_inventory.py --tags data/tag_sections.json
  python3 scripts/brand_inventory.py --tags data/tag_sections.json --fetch-samples 300
"""
import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.brands import load_registry, normalize, head_window  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROXY = 'https://weishang-store.pages.dev/szw2-x7k2m9'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
TYPE_HINTS = re.compile(
    r'短裤|女装|夹克|卫衣|短袖|衬衫|POLO|西裤|休闲裤|毛衣|童装|冲锋衣|手链|墨镜|羽绒|耳钉|帽子|戒指|项链|套装|'
    r'拖鞋|凉鞋|牛仔裤|高跟鞋|泳衣|靴子|钱包|拉杆箱|休闲鞋|热销|双肩包|三件套|半袖|长袖|皮带|腰带|围巾|香水|'
    r'SHORTS|JACKET|HOODIE|SHIRT|SWEATER|JEANS|PANTS|SUIT|BAG|SHOES|WATCH|HAT|SCARF|BELT|PERFUME', re.I)
LATIN_PHRASE = re.compile(r'[A-Za-z][A-Za-z&.\'\-]*(?:\s+[A-Za-z][A-Za-z&.\'\-]*){0,3}')
TYPE_WORDS = {
    'the', 'and', 'for', 'new', 'hot', 'hot-selling', 'selling', 'other', 'all', 'size',
    'sizes', 'men', 'mens', 'women', 'womens', 'kids', 'ladies', 'ladies\'', 'children',
    'children\'s', "children's", 'collection', 'series', 'quality', 'version', 'top',
    'wear', 'clothing', 'shirt', 'shirts', 'shorts', 'short', 'sleeves', 'sleeve',
    't-shirt', 't', 'tee', 'jacket', 'jackets', 'hoodie', 'hoodies', 'shoes', 'shoe',
    'bag', 'bags', 'watch', 'watches', 'belt', 'belts', 'suit', 'suits', 'trousers',
    'pants', 'jeans', 'sweater', 'sweaters', 'polo', 'vest', 'down', 'casual',
    'windbreaker', 'bracelet', 'sunglasses', 'earrings', 'stud', 'earring', 'ring',
    'rings', 'necklace', 'slippers', 'slipper', 'sandals', 'sandals', 'heels', 'heel',
    'boots', 'boot', 'purse', 'backpack', 'briefcase', 'decoration', 'waistcoat',
    'leather', 'hand', 'luggage', 'autumn', 'loafers', 'loafer', 'jewelry', 'perfume',
    'scarf', 'hat', 'hats', 'sale', 'wholesale', 'factory', 'original', 'premium',
    'style', 'styles', 'set', 'sets', 'down', 'coat', 'coats', 'knit', 'denim',
    'sneakers', 'sneaker', 'sandal', 'slipper', 'accessories', 'accessory',
    'couple', 'high', 'sales', 'autumn', 'winter', 'spring', 'summer', 'in',
    'ss', 'aw', 'fw', 'ml', 'crew', 'freestyle', 'edp', 'edt', 'parfum', 'sSSS',
    'xl', 'xxl', 'xxxl', '2xl', '3xl', '4xl', '5xl', 'm', 'l', 's', 'cm', 'mm',
}


def _base(word):
    w = word.lower().strip("'’")
    if w.endswith("'s") or w.endswith('’s'):
        w = w[:-2]
    return w


def _is_type_word(word):
    return _base(word) in TYPE_WORDS or word.lower() in TYPE_WORDS


def phrases(text):
    out = []
    for m in LATIN_PHRASE.finditer(text):
        words = [w for w in re.split(r'\s+', m.group(0).strip()) if w]
        keep = [w for w in words if not _is_type_word(w) and not w.isdigit() and len(w) > 1]
        if keep:
            out.append(' '.join(keep))
    return out


def fetch_titles(album, want, pages_cap=400):
    titles, ts = [], ''
    for _ in range(pages_cap):
        q = urllib.parse.urlencode({'album': album, 'op': 'items', 'ts': ts})
        req = urllib.request.Request(f'{PROXY}?{q}', headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.load(r)
        items = (j.get('result') or {}).get('items') or []
        titles += [normalize(it.get('title') or '') for it in items]
        pg = (j.get('result') or {}).get('pagination') or {}
        if len(titles) >= want or not pg.get('isLoadMore'):
            break
        ts = pg.get('pageTimestamp')
        if not ts:
            break
    return titles[:want]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tags', default=os.path.join(ROOT, 'data', 'tag_sections.json'))
    ap.add_argument('--sources', default='taizi,belts')
    ap.add_argument('--fetch-samples', type=int, default=0)
    ap.add_argument('--titles-json', default='')
    ap.add_argument('--min-count', type=int, default=5)
    ap.add_argument('--out', default=os.path.join(ROOT, 'data', 'brand_inventory.json'))
    ap.add_argument('--report', default=os.path.join(ROOT, 'data', 'brand_inventory_report.md'))
    args = ap.parse_args()

    reg = load_registry()
    tags = json.load(open(args.tags, encoding='utf-8')) if os.path.exists(args.tags) else []
    tag_rows = []
    missing = defaultdict(lambda: {'items': 0, 'tags': [], 'sections': Counter()})
    known_items = type_items = 0

    for t in tags:
        if t.get('section') == 'drop':
            continue
        name, count, section = t['tagName'], int(t.get('count') or 0), t.get('section') or ''
        hit = reg.match_tag(name)
        if hit:
            known_items += count
            tag_rows.append({'tag': name, 'count': count, 'section': section,
                             'decision': 'known', 'brand': hit['brand'], 'rule': hit['rule']})
            continue
        ph = [p for p in phrases(name) if not TYPE_HINTS.search(p)]
        if ph:
            cand = max(ph, key=len)
            missing[cand]['items'] += count
            missing[cand]['tags'].append(name)
            missing[cand]['sections'][section] += count
            tag_rows.append({'tag': name, 'count': count, 'section': section,
                             'decision': 'new_brand', 'candidate': cand})
        else:
            type_items += count
            tag_rows.append({'tag': name, 'count': count, 'section': section,
                             'decision': 'type_only'})

    title_rows, unknown = [], Counter()
    sources_cfg = {s['id']: s for s in json.load(open(os.path.join(ROOT, 'data', 'sources.json')))['sources']}
    for sid in [x for x in args.sources.split(',') if x.strip()]:
        src = sources_cfg.get(sid)
        if not src:
            continue
        if args.titles_json:
            titles = [normalize(x) for x in json.load(open(args.titles_json, encoding='utf-8'))]
        elif args.fetch_samples:
            titles = fetch_titles(src['album'], args.fetch_samples)
        else:
            continue
        branded = 0
        for title in titles:
            head = head_window(title)
            hit = reg.match_text(title, source=sid, section=src.get('targetSection') or '')
            if hit:
                branded += 1
                continue
            for p in phrases(head):
                unknown[p] += 1
        title_rows.append({'source': sid, 'titles': len(titles), 'branded': branded,
                           'branded_pct': round(branded / len(titles), 4) if titles else 0})

    inv = {
        'generatedAt': __import__('datetime').datetime.now(__import__('datetime').UTC).isoformat().replace('+00:00','Z'),
        'registry': {'brands': len(reg.brands), 'aliases': len(reg.aliases),
                     'codes': len(reg.code_map)},
        'tags': {'known_items': known_items, 'type_only_items': type_items,
                 'missing_brands': {k: {'items': v['items'], 'tags': v['tags'],
                                        'sections': dict(v['sections'])}
                                    for k, v in sorted(missing.items(), key=lambda kv: -kv[1]['items'])}},
        'titles': title_rows,
        'unknown_tokens': unknown.most_common(100),
        'tag_rows': tag_rows,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(inv, open(args.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    lines = ['# Brand inventory', '', f"generated: {inv['generatedAt']}", '',
             f"- registry: {inv['registry']['brands']} brands / {inv['registry']['aliases']} aliases / {inv['registry']['codes']} codes",
             f"- muzi tags: known-brand items {known_items}, type-only items {type_items}",
             f"- missing brands: **{len(missing)}**", '']
    if missing:
        lines += ['## Missing brands (add to data/brands.json)', '',
                  '| candidate | items | section | tags |', '|---|---:|---|---|']
        for cand, v in sorted(missing.items(), key=lambda kv: -kv[1]['items']):
            secs = ', '.join(f'{k}:{n}' for k, n in v['sections'].most_common())
            lines.append(f"| {cand} | {v['items']} | {secs} | {'; '.join(v['tags'][:3])} |")
        lines.append('')
    for row in title_rows:
        lines += [f"## {row['source']} titles", '',
                  f"- sampled {row['titles']}, branded {row['branded']} ({row['branded_pct']:.1%})", '']
    if unknown:
        lines += ['## Top unmatched head tokens', '', '| token | count |', '|---|---:|']
        lines += [f'| {tok} | {n} |' for tok, n in unknown.most_common(50)]
        lines.append('')
    open(args.report, 'w', encoding='utf-8').write('\n'.join(lines))

    print(f"INVENTORY brands_missing={len(missing)} tags_known_items={known_items} "
          f"type_only_items={type_items}")
    for cand, v in sorted(missing.items(), key=lambda kv: -kv[1]['items'])[:40]:
        print(f'  {v["items"]:6d}  {cand:28s} {dict(v["sections"])}')
    for row in title_rows:
        print(f"  {row['source']}: {row['branded']}/{row['titles']} branded ({row['branded_pct']:.1%})")
    print(f'wrote {args.out}')
    print(f'wrote {args.report}')


if __name__ == '__main__':
    main()

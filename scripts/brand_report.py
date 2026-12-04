#!/usr/bin/env python3
"""Brand coverage and accuracy gates for a built catalog.

Usage:
  python3 scripts/brand_report.py --catalog public/catalog
  python3 scripts/brand_report.py --catalog public/catalog --check
  python3 scripts/brand_report.py --catalog public/catalog --check-site
  python3 scripts/brand_report.py --eval-placement3 data/placement3/placement.json
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.brands import load_registry, head_window  # noqa: E402
from brand_inventory import phrases  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_FLOORS = {'muzi': 0.45, 'taizi': 0.55, 'belts': 0.65}
SOURCE_IDS = {'木子': 'muzi', '太子男装': 'taizi', '腰带货源': 'belts'}


def load_items(catalog):
    path = os.path.join(catalog, 'search-index.json')
    if os.path.exists(path):
        return json.load(open(path, encoding='utf-8'))
    items = []
    man = json.load(open(os.path.join(catalog, 'manifest.json'), encoding='utf-8'))
    for sec in man.get('sections', []):
        for leaf in sec.get('leaves', []):
            for rel in leaf.get('chunks', []):
                p = os.path.join(os.path.dirname(catalog), '..', rel)
                if os.path.exists(p):
                    items += json.load(open(p, encoding='utf-8'))['items']
    return items


def coverage(items):
    reg = load_registry()
    by_source = defaultdict(lambda: [0, 0])
    by_section = defaultdict(lambda: [0, 0])
    brands = Counter()
    unknown = Counter()
    for it in items:
        src = SOURCE_IDS.get(it.get('source'), it.get('source') or 'unknown')
        brand = reg.canonical(it.get('brand') or '')
        if brand and brand not in reg.brands:
            brand = ''
        by_source[src][0] += 1
        by_section[it.get('section') or 'unknown'][0] += 1
        if brand:
            by_source[src][1] += 1
            by_section[it.get('section') or 'unknown'][1] += 1
            brands[brand] += 1
        else:
            for p in phrases(head_window(it.get('title') or '')):
                unknown[p] += 1
    return by_source, by_section, brands, unknown


def check_site(catalog, items, min_items):
    path = os.path.join(catalog, 'brands.json')
    expected = {b for b, n in Counter(
        (load_registry().canonical(it.get('brand') or '') or '') for it in items).items()
        if b and n >= min_items}
    if not os.path.exists(path):
        return [f'missing {path}'], expected
    have = {b['name'] for b in json.load(open(path, encoding='utf-8')).get('brands', [])}
    return sorted(expected - have), expected


def eval_placement(path):
    reg = load_registry()
    rows = json.load(open(path, encoding='utf-8'))
    ok = tot = predicted = 0
    misses = []
    for r in rows:
        gt = reg.canonical(r.get('gt_brand') or '') or (r.get('gt_brand') or 'unknown')
        if gt in ('', 'unknown'):
            continue
        hit = reg.match_text(r.get('title') or '', section=r.get('section') or '')
        pred = hit['brand'] if hit else ''
        tot += 1
        if pred:
            predicted += 1
        if pred == gt:
            ok += 1
        else:
            misses.append((gt, pred, (r.get('title') or '')[:40]))
    return ok, tot, predicted, misses


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--catalog', default=os.path.join(ROOT, 'public', 'catalog'))
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--check-site', action='store_true')
    ap.add_argument('--min-brand-items', type=int, default=20)
    ap.add_argument('--min-branded-pct', type=float, default=0.55)
    ap.add_argument('--eval-placement3', default='')
    ap.add_argument('--json-out', default='')
    args = ap.parse_args()

    if args.eval_placement3:
        ok, tot, predicted, misses = eval_placement(args.eval_placement3)
        prec = ok / predicted if predicted else 0
        rec = ok / tot if tot else 0
        print(f'PLACEMENT3 precision={prec:.3f} recall={rec:.3f} correct={ok}/{tot} predicted={predicted}')
        for gt, pred, title in misses[:10]:
            print(f'  MISS gt={gt} pred={pred or "-"} {title}')
        if args.check and predicted and prec < 0.95:
            return 1

    if not os.path.isdir(args.catalog):
        print('no catalog at', args.catalog)
        return 1

    items = load_items(args.catalog)
    by_source, by_section, brands, unknown = coverage(items)
    total = len(items)
    branded = sum(v[1] for v in by_source.values())
    print(f'BRANDS items={total} branded={branded} ({branded / total:.1%})' if total else 'BRANDS no items')
    print('  by source:', {k: f'{v[1]}/{v[0]} ({v[1] / v[0]:.1%})' for k, v in sorted(by_source.items())})
    print('  by section:', {k: f'{v[1]}/{v[0]} ({v[1] / v[0]:.1%})' for k, v in sorted(by_section.items())})
    print('  top brands:', brands.most_common(15))
    if unknown:
        print('  unmatched head tokens:', unknown.most_common(15))

    failures = []
    if total and branded / total < args.min_branded_pct:
        failures.append(f'overall branded {branded / total:.1%} < {args.min_branded_pct:.0%}')
    for src, floor in DEFAULT_FLOORS.items():
        if src in by_source and by_source[src][0]:
            pct = by_source[src][1] / by_source[src][0]
            if pct < floor:
                failures.append(f'{src} branded {pct:.1%} < {floor:.0%}')

    if args.check_site:
        missing, expected = check_site(args.catalog, items, args.min_brand_items)
        print(f'SITE brands expected={len(expected)} missing={len(missing)}')
        if missing:
            print('  missing:', sorted(missing)[:20])
            failures += [f'missing site brand {b}' for b in missing]

    report = {
        'items': total, 'branded': branded,
        'bySource': {k: {'items': v[0], 'branded': v[1]} for k, v in by_source.items()},
        'bySection': {k: {'items': v[0], 'branded': v[1]} for k, v in by_section.items()},
        'brands': brands.most_common(), 'unknown': unknown.most_common(50),
        'failures': failures,
    }
    if args.json_out:
        json.dump(report, open(args.json_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    for f in failures:
        print('FAIL', f)
    print(f'BRANDCHECK failures={len(failures)}')
    return 1 if (args.check and failures) else 0


if __name__ == '__main__':
    sys.exit(main())

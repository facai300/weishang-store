#!/usr/bin/env python3
"""Turn a build plan into the Pages catalog plus versioned R2 shards."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.brands import load_registry  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEAF_NAMES = json.load(open(os.path.join(ROOT, 'data', 'leaf_names.json'), encoding='utf-8'))
BRAND_LOGOS = json.load(open(os.path.join(ROOT, 'data', 'brand_logos.json'), encoding='utf-8'))
try:
    STORE_CFG = json.load(open(os.path.join(ROOT, 'data', 'store.json'), encoding='utf-8'))
except Exception:  # noqa: BLE001
    STORE_CFG = {}
I18N_LANGS = ['en', 'ja', 'ko', 'es', 'fr', 'de', 'ru', 'ar']
CJK = re.compile(r'[\u3000-\u9fff\uff00-\uffef]+')


def title_hash(title):
    return hashlib.sha1(((title or '').strip() + '|v1').encode()).hexdigest()


def leaf_names(leaf_id, zh_name):
    table = LEAF_NAMES['types'].get(leaf_id)
    if table:
        names = dict(table)
        names['zh'] = zh_name
        return names
    latin = ' '.join(CJK.sub(' ', zh_name or '').split()) or zh_name or ''
    kw = LEAF_NAMES.get('keywords') or {}
    hit = next((k for k in sorted(kw, key=len, reverse=True) if k in (zh_name or '')), '')
    if hit:
        en_word = kw[hit]['en'].lower()
        names = {}
        for lang in I18N_LANGS:
            word = kw[hit][lang]
            if en_word and en_word in latin.lower():
                names[lang] = (latin if lang == 'en'
                               else re.sub(re.escape(en_word), word, latin, flags=re.I))
            else:
                names[lang] = f'{latin} {word}'.strip()
        names['zh'] = zh_name
        return names
    return {lang: latin for lang in ['zh'] + I18N_LANGS}

SHARD_COUNT = 256
SEARCH_SHARDS = 32
CHUNK = 50
SECTION_ORDER = ['clothing', 'sneakers', 'footwear', 'bags', 'watches', 'accessories', 'belts']
SECTION_NAMES = {'clothing': 'Clothing', 'sneakers': 'Sneakers', 'footwear': 'Footwear',
                 'bags': 'Bags', 'watches': 'Watches', 'accessories': 'Accessories',
                 'belts': 'Belts'}
SOURCE_IDS = {'木子': 'muzi', '太子男装': 'taizi', '腰带货源': 'belts'}


def fvn(s):
    h = 2166136261
    for b in str(s).encode('utf-8'):
        h ^= b
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def slug(s):
    import re
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'other'


def lite(it):
    return {'i': it['id'], 't': (it['title'] or '')[:80], 'b': it.get('brand', ''),
            'l': it.get('leafName', ''), 's': it.get('section', ''),
            'm': it.get('cleanImage') or it.get('image', ''), 'ts': it.get('ts', 0)}


def full(it):
    return {'id': it['id'], 'title': it['title'], 'image': it['image'],
            'images': (it.get('images') or [])[:10], 'cleanImage': it.get('cleanImage', ''),
            'brand': it.get('brand', ''), 'section': it.get('section', ''),
            'leaf': it.get('leaf', ''), 'leafName': it.get('leafName', ''),
            'type': it.get('type', ''), 'source': it.get('source', ''), 'ts': it.get('ts', 0)}


def load_clean_map(work_dir, r2_enabled):
    if not r2_enabled:
        p = os.path.join(work_dir, 'clean-map.json')
        return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    from lib import r2
    out = {}
    for n in range(SEARCH_SHARDS):
        key = f'meta/clean-map/shard-{n:02d}.json.gz'
        try:
            if r2.exists(key):
                out.update(r2.get_json_gz(key))
        except Exception:  # noqa: BLE001
            pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work-dir', default=os.path.join(ROOT, '.work'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'public', 'catalog'))
    ap.add_argument('--build-id', default=os.environ.get('GITHUB_RUN_ID', 'local'))
    ap.add_argument('--asset-base', default=os.environ.get('R2_PUBLIC_BASE', '').rstrip('/'))
    ap.add_argument('--feed-size', type=int, default=200)
    ap.add_argument('--search-boot', type=int, default=10000)
    ap.add_argument('--min-brand-items', type=int, default=20)
    ap.add_argument('--clean-working', action='store_true')
    ap.add_argument('--plan-prefix', default='')
    args = ap.parse_args()

    if args.clean_working:
        for f in ('search-index.json', 'products'):
            p = os.path.join(args.out, f)
            if os.path.isdir(p):
                shutil.rmtree(p)
            elif os.path.exists(p):
                os.remove(p)
        img = os.path.join(ROOT, 'public', 'images')
        if os.path.isdir(img):
            shutil.rmtree(img)
        print('CLEAN working files removed')
        return 0

    plan_path = os.path.join(args.work_dir, 'plan', 'plan.json')
    if os.path.exists(plan_path):
        plan = json.load(open(plan_path, encoding='utf-8'))
    elif args.plan_prefix:
        from lib import r2
        plan = r2.get_json_gz(f"{args.plan_prefix.rstrip('/')}/plan.json.gz")
        os.makedirs(os.path.dirname(plan_path), exist_ok=True)
        json.dump(plan, open(plan_path, 'w', encoding='utf-8'), ensure_ascii=False)
    else:
        raise SystemExit(f'no plan at {plan_path}')
    r2_enabled = bool(os.environ.get('R2_BUCKET'))
    cmap = load_clean_map(args.work_dir, r2_enabled)
    leaf_covers = load_leaf_covers(r2_enabled)

    items = []
    for it in plan['items']:
        rec = dict(it)
        sid = SOURCE_IDS.get(it.get('source'), 'other')
        if cmap.get(it['id']) == it.get('srcHash'):
            rec['cleanImage'] = f"{args.asset_base}/covers/{sid}/{it['id']}.webp" if args.asset_base else ''
        else:
            rec['cleanImage'] = ''
        items.append(rec)

    by_id = {it['id']: it for it in items}
    out = args.out
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, 'leaves'), exist_ok=True)

    # leaves, in plan order
    leaf_members = {}
    leaves_by_section = defaultdict(list)
    for leaf in plan['leaves']:
        members = [by_id[i] for i in leaf_ids(plan, leaf['id']) if i in by_id]
        members.sort(key=lambda x: (-(x.get('ts') or 0), -len(x.get('images') or []), str(x['id'])))
        chunks = []
        for n in range(0, len(members), CHUNK):
            fname = f"{leaf['id']}-{n // CHUNK:03d}.json"
            with open(os.path.join(out, 'leaves', fname), 'w', encoding='utf-8') as f:
                json.dump({'items': [lite(x) for x in members[n:n + CHUNK]]},
                          f, ensure_ascii=False, separators=(',', ':'))
            chunks.append(f'catalog/leaves/{fname}')
        brands = Counter(x.get('brand') for x in members if x.get('brand'))
        pin = (leaf_covers.get(leaf['id']) or {}).get('itemId')
        pinned = next((m for m in members if m['id'] == pin), None) if pin else None
        cover = pinned or pick_cover(members)
        leaf_members[leaf['id']] = members
        logo_meta = BRAND_LOGOS.get(leaf['id']) or {}
        leaves_by_section[leaf['section']].append({
            'id': leaf['id'], 'name': leaf['name'],
            'names': leaf_names(leaf['id'], leaf['name']), 'count': len(members),
            'cover': ((cover.get('cleanImage') or cover.get('image')) if pinned
                      else (cover['image'] if cover else '')),
            'coverClean': cover.get('cleanImage', '') if cover else '',
            **({'coverItemId': pinned['id']} if pinned else {}),
            **({'logo': f"{args.asset_base}/logos/watches/{logo_meta['slug']}.webp"}
               if logo_meta and args.asset_base else {}),
            'chunks': chunks,
            'brands': [{'name': k, 'count': v} for k, v in brands.most_common()],
        })

    meta_cfg = plan.get('sectionsMeta') or {}
    order = meta_cfg.get('order') or SECTION_ORDER
    name_cfg = meta_cfg.get('sections') or {}
    sections = []
    for sid in sorted(leaves_by_section, key=lambda s: order.index(s) if s in order else 99):
        ls = leaves_by_section[sid]
        if sid != 'clothing':
            ls.sort(key=lambda x: -x['count'])
        display = (name_cfg.get(sid) or {}).get('name') or SECTION_NAMES.get(sid, sid.title())
        sec_names = dict(LEAF_NAMES['sections'].get(sid) or {})
        sec_names['zh'] = (name_cfg.get(sid) or {}).get('nameCn') or sec_names.get('zh') or display
        sec_names.setdefault('en', display)
        sections.append({'id': sid, 'name': display, 'names': sec_names,
                         'nameCn': (name_cfg.get(sid) or {}).get('nameCn', ''), 'leaves': ls})

    total = len(by_id)
    sources = Counter(it.get('source') or 'unknown' for it in by_id.values())
    manifest = {
        'schema': 2, 'buildId': args.build_id, 'assetBase': args.asset_base,
        'store': {'name': STORE_CFG.get('name') or '木子',
                  'subtitle': 'Footwear · Clothing · Bags · Watches · Accessories',
                  'contact': STORE_CFG.get('contact') or {},
                  'totalItems': total},
        'sections': sections,
        'sources': [{'name': k, 'count': v} for k, v in sources.most_common()],
    }
    json.dump(manifest, open(os.path.join(out, 'manifest.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))

    recent = sorted(items, key=lambda x: -(x.get('ts') or 0))
    json.dump([full(x) for x in recent[:args.feed_size]],
              open(os.path.join(out, 'feed.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))
    json.dump([lite(x) for x in recent[:args.search_boot]],
              open(os.path.join(out, 'search-lite.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))

    reg = load_registry()
    counts, secs = Counter(), defaultdict(set)
    for it in items:
        b = reg.canonical(it.get('brand') or '')
        if not b or reg.status(b) != 'active':
            continue
        counts[b] += 1
        secs[b].add(it.get('section'))
    brand_rows = [{'name': b, 'display': (reg.brands.get(b) or {}).get('display', b),
                   'slug': slug(b), 'count': n, 'sections': sorted(secs[b])}
                  for b, n in counts.most_common() if n >= args.min_brand_items]
    json.dump({'minItems': args.min_brand_items, 'brands': brand_rows},
              open(os.path.join(out, 'brands.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, separators=(',', ':'))

    meta = {'items': total, 'leaves': sum(len(s['leaves']) for s in sections),
            'feed': min(args.feed_size, total), 'searchBoot': min(args.search_boot, total),
            'shards': SHARD_COUNT, 'buildId': args.build_id,
            'generatedAt': __import__('datetime').datetime.now(__import__('datetime').UTC)
            .isoformat().replace('+00:00', 'Z')}
    json.dump(meta, open(os.path.join(out, 'index-meta.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

    # working index for gates (never deployed)
    json.dump([full(x) for x in items], open(os.path.join(out, 'search-index.json'), 'w',
                                             encoding='utf-8'), ensure_ascii=False)

    write_shards(items, args.build_id, args.asset_base, r2_enabled, args.work_dir)
    write_i18n(items, leaf_members, args, r2_enabled, reg)
    write_published_ids(items, r2_enabled)
    print(f"FINALIZE items={total} sections={len(sections)} "
          f"leaves={meta['leaves']} brands={len(brand_rows)} build={args.build_id}")
    return 0


BAD_COVER = re.compile(r'尺码|码数|尺寸表|表格|下单|组合图|实拍|列表|对照|发货|物流|快递|单号|打包|仓库|delivery|shooting', re.I)


def pick_cover(members):
    for m in members:
        if m.get('cleanImage') and not BAD_COVER.search(m.get('title') or ''):
            return m
    for m in members:
        if m.get('cleanImage'):
            return m
    return members[0] if members else None


def leaf_ids(plan, leaf_id):
    """Plan items grouped by every leaf they belong to."""
    cache = plan.get('_leaf_index')
    if cache is None:
        idx = defaultdict(list)
        for it in plan['items']:
            for lid in (it.get('leaves') or [it.get('leaf')]):
                if lid:
                    idx[lid].append(it['id'])
        cache = dict(idx)
        plan['_leaf_index'] = cache
    return cache.get(leaf_id, [])


def write_published_ids(items, r2_enabled):
    """Remember what is live so vision never re-judges a published item."""
    if not r2_enabled:
        return
    from lib import r2
    import collections
    try:
        srcs = json.load(open(os.path.join(ROOT, 'data', 'sources.json'),
                              encoding='utf-8'))['sources']
    except Exception:  # noqa: BLE001
        return
    name_to_id = {s.get('name'): s['id'] for s in srcs}
    by_src = collections.defaultdict(list)
    for it in items:
        sid = name_to_id.get(it.get('source'), it.get('source') or 'other')
        by_src[sid].append(it['id'])
    for sid, ids in by_src.items():
        r2.put_json_gz(f'catalog/published-ids/{sid}.json.gz', sorted(ids))
    print('PUBLISHED-IDS', {k: len(v) for k, v in by_src.items()})


def load_leaf_covers(r2_enabled):
    data = {}
    try:
        data.update(json.load(open(os.path.join(ROOT, 'data', 'leaf_covers.json'), encoding='utf-8')))
    except Exception:  # noqa: BLE001
        pass
    if r2_enabled:
        from lib import r2
        try:
            key = 'meta/leaf_covers.json.gz'
            if r2.exists(key):
                remote = r2.get_json_gz(key) or {}
                for k, v in remote.items():
                    data.setdefault(k, v)  # repo file wins (manual overrides)
        except Exception:  # noqa: BLE001
            pass
    return data


def load_translations(lang):
    from lib import r2
    key = f'translate/v1/{lang}/index.json.gz'
    try:
        if r2.r2_enabled() and r2.exists(key):
            return r2.get_json_gz(key) or {}
    except Exception:  # noqa: BLE001
        pass
    return {}


def write_i18n(items, leaf_members, args, r2_enabled, reg):
    """Per-language title packs in R2; nothing is added to Pages."""
    if not r2_enabled:
        return
    from lib import r2
    prefix = f'catalog/v/{args.build_id}'
    recent = sorted(items, key=lambda x: -(x.get('ts') or 0))

    def lite_t(it, idx):
        row = lite(it)
        t = idx.get(title_hash(it.get('title')))
        if t:
            row['t'] = t
        return row

    for lang in I18N_LANGS:
        idx = load_translations(lang)
        if not idx:
            continue
        leaf_count = 0
        for leaf_id, members in leaf_members.items():
            pack = {}
            for it in members:
                t = idx.get(title_hash(it.get('title')))
                if t:
                    pack[it['id']] = t
            if pack:
                leaf_count += 1
                r2.put_json_gz(f'{prefix}/titles/{lang}/{leaf_id}.json.gz', pack)
        r2.put_json_gz(f'{prefix}/feed/{lang}.json.gz',
                       [lite_t(x, idx) for x in recent[:args.feed_size]])
        r2.put_json_gz(f'{prefix}/search-boot/{lang}.json.gz',
                       [lite_t(x, idx) for x in recent[:args.search_boot]])
        buckets = defaultdict(list)
        for it in items:
            buckets[fvn(it['id']) % SEARCH_SHARDS].append(lite_t(it, idx))
        for n in range(SEARCH_SHARDS):
            r2.put_json_gz(f'{prefix}/search/{lang}/{n:02x}.json.gz', buckets.get(n, []))
        print(f'I18N {lang} translated={len(idx)} leaves={leaf_count}', flush=True)


def write_shards(items, build_id, asset_base, r2_enabled, work_dir):
    buckets = defaultdict(list)
    for it in items:
        buckets[fvn(it['id']) % SHARD_COUNT].append(full(it))
    search = defaultdict(list)
    for it in items:
        search[fvn(it['id']) % SEARCH_SHARDS].append(lite(it))
    prefix = f'catalog/v/{build_id}'
    if r2_enabled:
        from lib import r2
        for n in range(SHARD_COUNT):
            r2.put_json_gz(f'{prefix}/products/{n:02x}.json.gz', buckets.get(n, []))
        for n in range(SEARCH_SHARDS):
            r2.put_json_gz(f'{prefix}/search/{n:02x}.json.gz', search.get(n, []))
    else:
        base = os.path.join(work_dir, 'r2', prefix)
        os.makedirs(os.path.join(base, 'products'), exist_ok=True)
        os.makedirs(os.path.join(base, 'search'), exist_ok=True)
        for n in range(SHARD_COUNT):
            json.dump(buckets.get(n, []), open(os.path.join(base, 'products', f'{n:02x}.json'), 'w',
                                               encoding='utf-8'), ensure_ascii=False)
        for n in range(SEARCH_SHARDS):
            json.dump(search.get(n, []), open(os.path.join(base, 'search', f'{n:02x}.json'), 'w',
                                              encoding='utf-8'), ensure_ascii=False)
    print(f'SHARDS products={SHARD_COUNT} search={SEARCH_SHARDS} -> {prefix}')


if __name__ == '__main__':
    sys.exit(main())

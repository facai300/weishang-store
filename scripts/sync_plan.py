#!/usr/bin/env python3
"""Plan a build: classify raw items, dedupe, cap leaves, shard cover work."""
import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.brands import load_registry  # noqa: E402
from lib import glm as glm_mod  # noqa: E402
from lib import vision_candidates  # noqa: E402
from lib.classify import clothing_type, brand_evidence, is_belt_product, is_non_product, TYPE_LEAF  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG_GROUPS = os.path.join(ROOT, 'data', 'tag_groups.json')
SOURCES = os.path.join(ROOT, 'data', 'sources.json')
SHARDS = 32


def slug(s):
    base = re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-')
    if base:
        return base
    return 'x' + hashlib.sha1((s or '').encode('utf-8')).hexdigest()[:8]


def hd(url):
    return re.sub(r'!320x320r|!\d+x\d+r', '!1080x1080r', url or '')


def src_hash(url):
    return hashlib.sha1(hd(url).encode('utf-8')).hexdigest()[:16]


def tag_sections():
    groups = json.load(open(TAG_GROUPS, encoding='utf-8'))
    cfg = json.load(open(os.path.join(ROOT, 'data', 'sections.json'), encoding='utf-8'))
    merge = cfg['merge']
    overrides = {int(k): v for k, v in (cfg.get('tag_overrides') or {}).items()}
    priority = {sid: i for i, sid in enumerate(
        ['bags', 'watches', 'belts', 'accessories', 'sneakers', 'clothing'])}
    sec_of = {}
    for s in groups['sections']:
        sid = merge.get(s['id'], s['id'])
        for tid in s['tags']:
            old = sec_of.get(tid)
            if old is None or priority.get(sid, 99) < priority.get(old, 99):
                sec_of[tid] = sid
    for tid, sid in overrides.items():
        sec_of[tid] = sid
    return sec_of


def fetch_ok(work_dir, source):
    p = os.path.join(work_dir, f'fetch-{source}.json')
    if not os.path.exists(p):
        return None
    try:
        return bool(json.load(open(p, encoding='utf-8')).get('ok'))
    except Exception:  # noqa: BLE001
        return False


SECTION_RULES = [
    ('sneakers', r'鞋|靴|拖鞋|凉鞋|乐福|Shoes?|Sneaker|Slipper|Boot|Heel|Loafers?'),
    ('bags', r'包|背包|公文包|钱包|手拿|Bags?|Backpack|Briefcase|Purse|Wallet|Hand ?bag'),
    ('watches', r'腕表|手表|Watches?|Watch'),
    ('belts', r'腰带|皮带|Belts?'),
    ('accessories', r'墨镜|眼镜|帽子|帽|围巾|项链|手链|耳钉|耳环|戒指|香水|泳衣|首饰|配饰|'
                    r'Sunglass|Hat|Scarf|Necklace|Bracelet|Earring|Ring|Perfume|Swimsuit|Accessor'),
    ('clothing', r'羽绒|夹克|卫衣|毛衣|衬衫|短袖|套装|裤|裙|大衣|风衣|马甲|冲锋衣|女装|男装|童装|'
                 r'服饰|服装|Clothing|Jacket|Hoodie|Sweater|Shirt|Pants|Jeans|Suit|Dress|Skirt|Coat|Vest'),
]


def section_from_name(name):
    for sec, pat in SECTION_RULES:
        if re.search(pat, name or '', re.I):
            return sec
    return ''


def dhash_bytes(data):
    from PIL import Image
    import io
    img = Image.open(io.BytesIO(data)).convert('L').resize((9, 8))
    px = list(img.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            left = px[row * 9 + col]
            right = px[row * 9 + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def fetch_hash(url):
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=20) as r:
            return dhash_bytes(r.read())
    except Exception:  # noqa: BLE001
        return None


def hamming(a, b):
    return bin(a ^ b).count('1')


def dedupe_images(raw_items, dropped, workers=16, threshold=6):
    """Cluster near-identical covers (dHash) and keep the newest/biggest item."""
    todo = [it for it in raw_items if it.get('imgs')]
    if not todo:
        return raw_items
    urls = [(it.get('imgs') or [''])[0] for it in todo]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        hashes = list(ex.map(fetch_hash, urls))
    order = sorted(range(len(todo)), key=lambda i: (-(todo[i].get('ts') or 0), -len(todo[i].get('imgs') or [])))
    kept_idx = []
    buckets = defaultdict(list)
    drop_ids = set()
    for i in order:
        h = hashes[i]
        if h is None:
            kept_idx.append(i)
            continue
        cands = []
        for band in range(8):
            key = (band, (h >> (band * 8)) & 0xFF)
            cands.extend(buckets.get(key, ()))
        dup = None
        for j in cands:
            if hamming(h, hashes[j]) <= threshold:
                dup = j
                break
        if dup is not None:
            drop_ids.add(todo[i]['id'])
            continue
        kept_idx.append(i)
        for band in range(8):
            key = (band, (h >> (band * 8)) & 0xFF)
            buckets[key].append(i)
    dropped['duplicate_image'] += len(drop_ids)
    return [it for it in raw_items if it['id'] not in drop_ids]


def load_raw(work_dir, source, r2_enabled):
    base = os.path.join(work_dir, 'raw', source)
    items_path = os.path.join(base, 'items.json')
    tags_path = os.path.join(base, 'tags.json')
    ok = fetch_ok(work_dir, source)
    if os.path.exists(items_path):
        items = json.load(open(items_path, encoding='utf-8'))
        tags = json.load(open(tags_path, encoding='utf-8')) if os.path.exists(tags_path) else []
        return items, tags, 'fresh' if ok is not False else 'last_good'
    if r2_enabled:
        from lib import r2
        key = f'raw/latest/{source}/items.json.gz'
        if r2.exists(key):
            items = r2.get_json_gz(key)
            tags_key = f'raw/latest/{source}/tags.json.gz'
            tags = r2.get_json_gz(tags_key) if r2.exists(tags_key) else []
            return items, tags, 'fresh' if ok else 'last_good'
    return [], [], 'missing'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work-dir', default=os.path.join(ROOT, '.work'))
    ap.add_argument('--sources', default='all')
    ap.add_argument('--run-id', default=os.environ.get('GITHUB_RUN_ID', 'local'))
    ap.add_argument('--cap', type=int, default=5000)
    ap.add_argument('--dedupe-title-max', dest='dedupe_title_max', type=int, default=20,
                    help='only merge identical titles repeated at most N times in a leaf')
    ap.add_argument('--shards', type=int, default=SHARDS)
    ap.add_argument('--json-out', default='')
    ap.add_argument('--upload', action='store_true')
    args = ap.parse_args()

    src_cfg = {s['id']: s for s in json.load(open(SOURCES, encoding='utf-8'))['sources']}
    wanted = ([x for x, cfg in src_cfg.items() if cfg.get('enabled', True)]
              if args.sources == 'all' else [x for x in args.sources.split(',') if x])
    r2_enabled = bool(os.environ.get('R2_BUCKET'))
    tag_sec = tag_sections()
    sections_cfg = json.load(open(os.path.join(ROOT, 'data', 'sections.json'), encoding='utf-8'))
    sec_names = sections_cfg['sections']
    leaf_remap = {str(k): v for k, v in (sections_cfg.get('tag_leaf_remap') or {}).items()}
    vision_cfg = glm_mod.config()
    vision_on = glm_mod.enabled() and bool(vision_cfg.get('enabled', True))
    if not vision_on:
        print('  VISION skipped (disabled or ZHIPU_API_KEY missing)', flush=True)
    reg = load_registry()

    items = {}
    leaves = defaultdict(lambda: {'section': '', 'name': '', 'items': []})
    source_status = {}
    dropped = Counter()
    vision_moved = 0
    vision_brand = 0
    vision_rescued = 0
    vision_pending_total = 0

    for sid in wanted:
        src = src_cfg[sid]
        raw, tags, status = load_raw(args.work_dir, sid, r2_enabled)
        source_status[sid] = {'status': status, 'count': len(raw)}
        if not raw:
            continue
        tag_meta = {t['tagId']: t for t in tags} if tags else {}
        src_sec = {}
        for tid, t in tag_meta.items():
            secid = (tag_sec.get(tid) or section_from_name(t.get('tagName'))
                     or section_from_name(t.get('group')) or (src.get('targetSection') or ''))
            if secid:
                src_sec[tid] = secid
        published_ids = vision_candidates.load_published(sid) if vision_on else set()
        if vision_on and published_ids is None:
            print(f'  vision {sid}: no published baseline yet; recording this run instead',
                  flush=True)
        if src.get('dedupe_images'):
            raw = dedupe_images(raw, dropped)
            source_status[sid]['count'] = len(raw)
        seen_dup = {}
        pending_tags = []
        for it in raw:
            iid = it.get('id')
            title = it.get('title') or ''
            imgs = [hd(u) for u in (it.get('imgs') or []) if isinstance(u, str)]
            if not iid or not imgs:
                dropped['no_image'] += 1
                continue
            if is_non_product(title):
                dropped['non_product'] += 1
                continue
            mode = src.get('classify') or 'title'
            if src.get('dedupe'):
                tkey = re.sub(r'\s+', '', title)[:120] + '|' + src_hash(imgs[0])
                if tkey in seen_dup:
                    dropped['duplicate'] += 1
                    continue
                seen_dup[tkey] = iid
            members = []
            if mode == 'tags':
                tids = it.get('tagIds') or ([it['tagId']] if it.get('tagId') else [])
                brand, rule = '', ''
                for tid in tids:
                    tname = (tag_meta.get(tid) or {}).get('tagName') or ''
                    hit = reg.match_tag(tname) or {}
                    if hit.get('brand'):
                        brand, rule = hit['brand'], hit.get('rule', '')
                        break
                if not brand:
                    ev = brand_evidence(title, source=sid,
                                        section=src.get('targetSection') or 'clothing') or {}
                    if ev.get('tier', 0) >= 65:
                        brand, rule = ev['brand'], ev.get('rule', '')
                pending_tags.append({'iid': iid, 'title': title, 'imgs': imgs,
                                     'ts': it.get('ts') or 0, 'tids': tids,
                                     'brand': brand, 'rule': rule})
                continue
            elif (src.get('targetSection') or 'clothing') == 'belts':
                if not is_belt_product(title):
                    dropped['no_belt'] += 1
                    continue
                ev = brand_evidence(title, source=sid, section='belts') or {}
                brand, rule = ev.get('brand', ''), ev.get('rule', '')
                leaf_name = brand or 'Other'
                members = [(f'belts-{slug(leaf_name)}', leaf_name, 'belts')]
                typ = 'belt'
            else:
                target = src.get('targetSection') or 'clothing'
                c = clothing_type(title, source=sid, section=target)
                if not c:
                    dropped['no_type'] += 1
                    continue
                key, name, _ = c
                members = [(f'{target}-{key}', name, target)]
                ev = brand_evidence(title, source=sid, section=target) or {}
                brand, rule = ev.get('brand', ''), ev.get('rule', '')
                typ = key
            if not brand and src.get('defaultBrand'):
                brand, rule = src['defaultBrand'], 'source_default'
            if iid in items:
                if not items[iid]['brand'] and brand:
                    items[iid]['brand'] = brand
                continue
            primary = members[0]
            rec = {
                'id': iid, 'title': title, 'ts': it.get('ts') or 0,
                'image': imgs[0], 'images': imgs, 'srcHash': src_hash(imgs[0]),
                'brand': brand, 'brandRule': rule, 'type': typ,
                'section': primary[2], 'sectionName': sec_names.get(primary[2], {}).get('name', primary[2]),
                'leaf': primary[0], 'leafName': primary[1],
                'leaves': [m[0] for m in members], 'source': src['name'],
            }
            items[iid] = rec
            for lid, leaf_name, secid in members:
                leaves[lid]['section'] = secid
                leaves[lid]['name'] = leaf_name
                leaves[lid]['items'].append(iid)

        # Vision results are produced by the `vision` job and read from the R2
        # cache here. Never-published items only; the live catalog is untouched.
        vis = {}
        vision_pending = 0
        if pending_tags and vision_on and published_ids is not None:
            need = []
            for p in pending_tags:
                if p['iid'] in published_ids:
                    continue
                placed = any(tid in src_sec for tid in p['tids'])
                if placed and (p['brand'] or
                               vision_candidates.is_jeans(tag_meta, p['tids'], p['title'])):
                    continue
                need.append(p)
            cache = glm_mod.prefetch([p['imgs'][0] for p in need]) if need else {}
            for p in need:
                r = cache.get(p['imgs'][0]) or glm_mod.cached(p['imgs'][0])
                if r:
                    vis[p['iid']] = r
                else:
                    vision_pending += 1
            vision_pending_total += vision_pending
        for p in pending_tags:
            iid, title, imgs = p['iid'], p['title'], p['imgs']
            brand, rule = p['brand'], p['rule']
            v = vis.get(iid) or {}
            try:
                conf = float(v.get('confidence') or 0)
            except (TypeError, ValueError):
                conf = 0.0
            vtype = v.get('type') if conf >= vision_cfg.get('minTypeConfidence', 0.7) else ''
            vsec = v.get('section') if conf >= vision_cfg.get('minTypeConfidence', 0.7) else ''
            if (not brand) and v.get('brand') and conf >= vision_cfg.get('minBrandConfidence', 0.8):
                canon = reg.canonical(v['brand'])
                if canon and reg.status(canon) == 'active':
                    brand, rule = canon, 'glm'
                    vision_brand += 1
            if not brand and src.get('defaultBrand'):
                brand, rule = src['defaultBrand'], 'source_default'
            seen_leaf = set()
            members = []
            women_tag = False
            moved = False
            rescued = False
            if src.get('leafBy') == 'brand':
                leaf_name = brand or 'Other'
                secid = src.get('targetSection') or 'bags'
                members = [(f'{secid}-{slug(leaf_name)}', leaf_name, secid)]
            else:
                for tid in p['tids']:
                    secid = src_sec.get(tid)
                    if not secid:
                        continue
                    tname = (tag_meta.get(tid) or {}).get('tagName') or ''
                    leaf_name = leaf_remap.get(str(tid), tname)
                    if tname == "Ladies' wear女装":
                        women_tag = True
                        c = clothing_type(title, source=sid, section='clothing')
                        if c:
                            key = c[0]
                            if key == 'pants':
                                leaf_name = 'Suit trousers西裤' if '西裤' in title else TYPE_LEAF['pants']
                            else:
                                leaf_name = TYPE_LEAF.get(key) or ''
                        elif vtype in TYPE_LEAF:
                            # vision settled a women's type the title could not
                            leaf_name = TYPE_LEAF[vtype]
                            moved = True
                        else:
                            continue
                        if not leaf_name:
                            continue
                        secid = 'clothing'
                    lid = f'{secid}-{slug(leaf_name)}'
                    if lid in seen_leaf:
                        continue
                    seen_leaf.add(lid)
                    members.append((lid, leaf_name, secid))
                if not members and vsec in sec_names and conf >= vision_cfg.get('minTypeConfidence', 0.7):
                    # nothing mapped to a section: let vision place the item
                    if vsec == 'clothing' and vtype in TYPE_LEAF:
                        leaf_name = TYPE_LEAF[vtype]
                    else:
                        leaf_name = brand or 'Other'
                    members = [(f'{vsec}-{slug(leaf_name)}', leaf_name, vsec)]
                    vision_rescued += 1
                    rescued = True
            if not members:
                dropped['women_untyped' if women_tag else 'no_tag_section'] += 1
                continue
            jeans = vision_candidates.is_jeans(tag_meta, p['tids'], title)
            if (not brand and v and not jeans
                    and (published_ids is None or iid not in published_ids)):
                # vision was asked and still found no brand: keep it off the site
                dropped['no_brand'] += 1
                continue
            if moved:
                vision_moved += 1
            if iid in items:
                if not items[iid]['brand'] and brand:
                    items[iid]['brand'] = brand
                continue
            primary = members[0]
            rec = {
                'id': iid, 'title': title, 'ts': p['ts'],
                'image': imgs[0], 'images': imgs, 'srcHash': src_hash(imgs[0]),
                'brand': brand, 'brandRule': rule, 'type': '',
                'section': primary[2], 'sectionName': sec_names.get(primary[2], {}).get('name', primary[2]),
                'leaf': primary[0], 'leafName': primary[1],
                'leaves': [m[0] for m in members], 'source': src['name'],
            }
            if rescued:
                rec['vres'] = True
            items[iid] = rec
            for lid, leaf_name, secid in members:
                leaves[lid]['section'] = secid
                leaves[lid]['name'] = leaf_name
                leaves[lid]['items'].append(iid)

    # A leaf that exists only because vision rescued items must be substantial;
    # otherwise those items stay unlisted instead of making a one-item tile.
    tiny = [lid for lid, m in leaves.items()
            if m['items'] and len(m['items']) < 50
            and all(items.get(i, {}).get('vres') for i in m['items'])]
    for lid in tiny:
        for iid in leaves[lid]['items']:
            if items.pop(iid, None) is not None:
                dropped['vision_leaf_small'] += 1
        leaves.pop(lid, None)
    if tiny:
        print(f'  vision leaves dropped (<50): {len(tiny)}', flush=True)

    name_to_id = {cfg['name']: sid for sid, cfg in src_cfg.items()}
    title_sources = {sid for sid, cfg in src_cfg.items() if cfg.get('dedupe_title')}
    capped = []
    for leaf_id, meta in leaves.items():
        ids = meta['items']
        ids.sort(key=lambda i: (-(items[i]['ts'] or 0), -len(items[i]['images']), str(i)))

        def title_key(iid):
            src_id = name_to_id.get(items[iid].get('source'), '')
            if src_id not in title_sources:
                return ''
            return re.sub(r'[^0-9a-z\u4e00-\u9fff]+', '',
                          (items[iid]['title'] or '').lower())[:80]

        # A title shared by many items is a template ("2026New autumn/winter
        # collection\u2026"), not a repost; collapsing it would gut the leaf.
        freq = {}
        for i in ids:
            k = title_key(i)
            if k:
                freq[k] = freq.get(k, 0) + 1
        kept, seen_titles = [], set()
        for i in ids:
            key = title_key(i)
            if key and freq[key] <= args.dedupe_title_max:
                if key in seen_titles:
                    dropped['duplicate_title'] += 1
                    continue
                seen_titles.add(key)
            kept.append(i)
        ids = kept
        src_ids = {name_to_id.get(items[i].get('source'), '') for i in ids}
        leaf_cap = max([args.cap] + [int(src_cfg[x].get('cap') or 0) for x in src_ids if x])
        if len(ids) > leaf_cap:
            capped.append((leaf_id, len(ids)))
        meta['items'] = ids[:leaf_cap]

    kept_map = {lid: set(meta['items']) for lid, meta in leaves.items() if meta['items']}
    live_leaves = set(kept_map)
    for iid in list(items):
        kept = [l for l in items[iid]['leaves'] if iid in kept_map.get(l, ())]
        if not kept:
            items.pop(iid)
            continue
        items[iid]['leaves'] = kept
        primary = kept[0]
        items[iid]['leaf'] = primary
        items[iid]['leafName'] = leaves[primary]['name']
        items[iid]['section'] = leaves[primary]['section']
        items[iid]['sectionName'] = sec_names.get(leaves[primary]['section'], {}).get('name', leaves[primary]['section'])
    leaves = {lid: m for lid, m in leaves.items() if m['items']}

    plan = {
        'runId': args.run_id,
        'sources': source_status,
        'items': list(items.values()),
        'leaves': [{'id': lid, 'section': m['section'], 'name': m['name'],
                    'count': len(m['items'])} for lid, m in sorted(leaves.items()) if m['items']],
        'capped': capped,
        'sectionsMeta': sections_cfg,
        'dropped': dict(dropped),
    }
    out_dir = os.path.join(args.work_dir, 'plan')
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'plan.json'), 'w', encoding='utf-8') as f:
        json.dump(plan, f, ensure_ascii=False, separators=(',', ':'))

    # cover work shards: only items whose srcHash is not in the clean map
    clean_map = load_clean_map(r2_enabled)
    todo = [i for i in plan['items'] if clean_map.get(i['id']) != i['srcHash']]
    buckets = defaultdict(list)
    for i in todo:
        buckets[fvn(i['id']) % args.shards].append(
            {'id': i['id'], 'source': i['source'], 'image': i['image'], 'srcHash': i['srcHash']})
    jobs_dir = os.path.join(args.work_dir, 'clean-jobs')
    os.makedirs(jobs_dir, exist_ok=True)
    for n in range(args.shards):
        with open(os.path.join(jobs_dir, f'shard-{n:02d}.json'), 'w', encoding='utf-8') as f:
            json.dump(buckets.get(n, []), f, ensure_ascii=False, separators=(',', ':'))

    if args.upload and r2_enabled:
        from lib import r2
        r2.put_json_gz(f'builds/{args.run_id}/plan.json.gz', plan)
        for n in range(args.shards):
            r2.put_json_gz(f'builds/{args.run_id}/clean-jobs/shard-{n:02d}.json.gz',
                           buckets.get(n, []))

    summary = {
        'runId': args.run_id, 'items': len(plan['items']), 'leaves': len(plan['leaves']),
        'sources': source_status, 'dropped': dict(dropped), 'capped': capped,
        'needClean': len(todo), 'cleanMaped': len(todo) != len(plan['items']),
        'vision': {'enabled': vision_on, 'moved': vision_moved,
                   'brandFilled': vision_brand, 'rescued': vision_rescued,
                   'pending': vision_pending_total, **glm_mod.stats()},
        'degraded': any(v['status'] != 'fresh' for v in source_status.values()),
    }
    with open(os.path.join(args.work_dir, 'plan-summary.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    if args.json_out:
        with open(args.json_out, 'w', encoding='utf-8') as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
    print(f"PLAN items={summary['items']} leaves={summary['leaves']} "
          f"need_clean={summary['needClean']} degraded={summary['degraded']}")
    print('  sources', source_status)
    if capped:
        print('  capped', capped[:10])
    return 0


def fvn(s):
    h = 2166136261
    for b in str(s).encode('utf-8'):
        h ^= b
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def load_clean_map(r2_enabled, prefix='meta/clean-map'):
    if not r2_enabled:
        local = os.path.join(ROOT, '.work', 'clean-map.json')
        if os.path.exists(local):
            return json.load(open(local, encoding='utf-8'))
        return {}
    from lib import r2
    out = {}
    for n in range(SHARDS):
        key = f'{prefix}/shard-{n:02d}.json.gz'
        try:
            if r2.exists(key):
                out.update(r2.get_json_gz(key))
        except Exception:  # noqa: BLE001
            pass
    return out


if __name__ == '__main__':
    sys.exit(main())

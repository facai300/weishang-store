"""Pick the items that need a vision judgment.

Only items that have never been published are considered, so the existing
catalog is never re-processed. Within those, vision runs when the
deterministic rules cannot place the item (no section, unknown women's type),
when the item sits in a catch-all leaf, or when its brand is still empty.
"""
import hashlib
import json
import os
import re

from . import r2
from .brands import load_registry
from .classify import brand_evidence, is_non_product

PUBLISHED_KEY = 'catalog/published-ids/{source}.json.gz'


def _hd(url):
    """Same normalisation the plan uses, so the cache key matches."""
    return re.sub(r'!320x320r|!\d+x\d+r', '!1080x1080r', url or '')


def load_published(source):
    """Ids of the live catalog, or None before it has ever been recorded.

    None means the pipeline has not published with this feature yet, so no
    item may be treated as "new" — otherwise the whole catalog would be
    re-judged on the first run.
    """
    try:
        key = PUBLISHED_KEY.format(source=source)
        if r2.r2_enabled() and r2.exists(key):
            return set(r2.get_json_gz(key) or [])
    except Exception:  # noqa: BLE001
        pass
    return None


def load_raw(source, work_dir='.work'):
    base = os.path.join(work_dir, 'raw', source)
    ip = os.path.join(base, 'items.json')
    tp = os.path.join(base, 'tags.json')
    if os.path.exists(ip):
        items = json.load(open(ip, encoding='utf-8'))
        tags = json.load(open(tp, encoding='utf-8')) if os.path.exists(tp) else []
        return items, tags
    if r2.r2_enabled():
        ik = f'raw/latest/{source}/items.json.gz'
        if r2.exists(ik):
            tk = f'raw/latest/{source}/tags.json.gz'
            return (r2.get_json_gz(ik),
                    r2.get_json_gz(tk) if r2.exists(tk) else [])
    return [], []


def build_sec_map(tag_meta, tag_sec, src, section_from_name):
    sec = {}
    for tid, t in tag_meta.items():
        secid = (tag_sec.get(tid) or section_from_name(t.get('tagName'))
                 or section_from_name(t.get('group')) or (src.get('targetSection') or ''))
        if secid:
            sec[tid] = secid
    return sec


JEANS_RE = re.compile(r'牛仔|jeans|denim', re.I)


def is_jeans(tag_meta, tids, title):
    for tid in tids:
        tname = (tag_meta.get(tid) or {}).get('tagName') or ''
        if JEANS_RE.search(tname):
            return True
    return bool(JEANS_RE.search(title or ''))


def item_candidate(it, tag_meta, src_sec, reg, sid, src):
    """Return (is_candidate, tids, brand, reason) for one raw item.

    Vision is only asked for what the rules could not settle: a missing
    category, or a missing brand. Jeans are exempt from the brand rule.
    """
    iid = it.get('id')
    title = it.get('title') or ''
    imgs = it.get('imgs') or []
    if not iid or not imgs or is_non_product(title):
        return False, [], '', ''
    tids = it.get('tagIds') or ([it['tagId']] if it.get('tagId') else [])
    brand = ''
    for tid in tids:
        tname = (tag_meta.get(tid) or {}).get('tagName') or ''
        hit = reg.match_tag(tname) or {}
        if hit.get('brand'):
            brand = hit['brand']
            break
    if not brand:
        ev = brand_evidence(title, source=sid,
                            section=src.get('targetSection') or 'clothing') or {}
        if ev.get('tier', 0) >= 65:
            brand = ev.get('brand', '')
    placed = any(tid in src_sec for tid in tids)
    if not placed:
        return True, tids, brand, 'unplaced'
    if not brand and not is_jeans(tag_meta, tids, title):
        return True, tids, brand, 'no_brand'
    return False, tids, brand, ''


def shard_of(iid, shards):
    h = int(hashlib.sha1(str(iid).encode()).hexdigest()[:8], 16)
    return h % max(1, shards)


def select(work_dir, source, src, vision_cfg, tag_sec, section_from_name, shard=None):
    """Candidates for one source, optionally restricted to one shard."""
    items, tags = load_raw(source, work_dir)
    tag_meta = {t['tagId']: t for t in tags} if tags else {}
    src_sec = build_sec_map(tag_meta, tag_sec, src, section_from_name)
    published = load_published(source)
    if published is None:
        return [], {'no_published_baseline': 1}
    shards = int(vision_cfg.get('shards') or 4)
    reg = load_registry()
    out = []
    counts = {}
    for it in items:
        iid = it.get('id')
        if iid in published:
            continue
        ok, tids, brand, reason = item_candidate(
            it, tag_meta, src_sec, reg, source, src)
        if not ok:
            continue
        counts[reason] = counts.get(reason, 0) + 1
        if shard is not None and shard_of(iid, shards) != shard:
            continue
        out.append({'id': iid, 'title': it.get('title') or '',
                    'image': _hd((it.get('imgs') or [''])[0]), 'reason': reason})
    return out, counts

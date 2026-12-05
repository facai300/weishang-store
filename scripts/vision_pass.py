#!/usr/bin/env python3
"""Ask GLM about never-published items that the rules could not place.

Results are cached in R2 by image hash, so planning only reads them back.
Exit code is always 0: a vision failure must never block a deploy.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sync_plan  # noqa: E402
from lib import glm  # noqa: E402
from lib import vision_candidates  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', default='')
    ap.add_argument('--sources', default='')
    ap.add_argument('--shard', default='0/4')
    ap.add_argument('--max', type=int, default=0)
    ap.add_argument('--work-dir', default=os.path.join(ROOT, '.work'))
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    cfg = glm.config()
    if not glm.enabled():
        print('VISION skipped (disabled or ZHIPU_API_KEY missing)', flush=True)
        return 0

    idx, total = (int(x) for x in args.shard.split('/'))
    limit = args.max or int(cfg.get('maxPerShard') or 1500)
    src_cfg = {s['id']: s for s in json.load(open(os.path.join(ROOT, 'data', 'sources.json'),
                                                  encoding='utf-8'))['sources']}
    if args.source:
        sources = [args.source]
    elif args.sources and args.sources != 'all':
        sources = [x.strip() for x in args.sources.split(',') if x.strip()]
    else:
        sources = [sid for sid, s in src_cfg.items() if s.get('enabled', True)]
    tag_sec = sync_plan.tag_sections()

    grand = {'selected': 0, 'sent': 0}
    for sid in sources:
        src = src_cfg.get(sid)
        if not src:
            continue
        items, counts = vision_candidates.select(
            args.work_dir, sid, src, cfg, tag_sec, sync_plan.section_from_name, shard=idx)
        items = items[:limit]
        print(f'  {sid}: shard {args.shard} candidates={len(items)} pool={counts}', flush=True)
        if not items or args.dry_run:
            continue
        jobs = [(it['id'], it['image'], it['title']) for it in items]
        glm.classify_many(jobs, limit=limit)
        grand['selected'] += len(items)
        grand['sent'] += glm.stats()['calls']
        print(f"  {sid}: vision {glm.stats()}", flush=True)

    print(f"VISION shard={args.shard} selected={grand['selected']} sent={grand['sent']} "
          f"stats={glm.stats()}", flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())

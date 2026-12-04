#!/usr/bin/env python3
"""Clean one shard of cover images and upload them to R2 (incremental)."""
import argparse
import json
import os
import shutil
import sys
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib.common import cutout  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARDS = 32
SOURCE_IDS = {'木子': 'muzi', '太子男装': 'taizi', '腰带货源': 'belts'}


def clean_one(task):
    item, tmp_dir = task
    dst = os.path.join(tmp_dir, f"{item['id']}.webp")
    try:
        cutout(item['image'], dst, max_side=480)
        return item['id'], dst, None
    except Exception as e:  # noqa: BLE001
        return item['id'], None, str(e)[:120]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work-dir', default=os.path.join(ROOT, '.work'))
    ap.add_argument('--shard', type=int, required=True)
    ap.add_argument('--shards', type=int, default=SHARDS)
    ap.add_argument('--workers', type=int, default=2)
    ap.add_argument('--upload', action='store_true')
    ap.add_argument('--local-out', default='', help='write covers here instead of R2')
    ap.add_argument('--max-gb', type=float, default=9.0)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--plan-prefix', default='')
    args = ap.parse_args()

    todo_path = os.path.join(args.work_dir, 'clean-jobs', f'shard-{args.shard:02d}.json')
    todo = None
    if os.path.exists(todo_path):
        todo = json.load(open(todo_path, encoding='utf-8'))
    elif args.plan_prefix:
        from lib import r2
        key = f"{args.plan_prefix.rstrip('/')}/clean-jobs/shard-{args.shard:02d}.json.gz"
        if r2.exists(key):
            todo = r2.get_json_gz(key)
    if todo is None:
        print(f'no clean job at {todo_path}')
        return 0
    if args.limit:
        todo = todo[:args.limit]

    tmp_dir = os.path.join('/tmp', f'clean-{args.shard}')
    os.makedirs(tmp_dir, exist_ok=True)

    if args.upload:
        from lib import r2
        if is_over_capacity(r2, args.max_gb):
            print(f'CAPACITY HARD covers > {args.max_gb}GB; skipping clean')
            write_summary(args, {'ok': 0, 'fail': 0, 'skip': 0, 'capacityHard': True})
            return 0

    done = {}
    ok = fail = skip = 0
    failures = []
    item_map = {it['id']: it for it in todo}
    tasks = [(it, tmp_dir) for it in todo]
    with ProcessPoolExecutor(max_workers=max(1, args.workers),
                             mp_context=mp.get_context('spawn')) as ex:
        for iid, path, err in ex.map(clean_one, tasks, chunksize=1):
            if err or not path:
                fail += 1
                failures.append({'id': iid, 'error': err})
                continue
            try:
                if args.upload:
                    src = item_map.get(iid, {}).get('source', '')
                    sid = SOURCE_IDS.get(src, 'other')
                    r2.upload_file(path, f'covers/{sid}/{iid}.webp',
                                   'image/webp', 'public,max-age=31536000,immutable')
                elif args.local_out:
                    dst_dir = os.path.join(args.local_out, 'covers', 'x')
                    os.makedirs(dst_dir, exist_ok=True)
                    shutil.copy(path, os.path.join(dst_dir, f'{iid}.webp'))
                ok += 1
                done[iid] = item_map[iid]['srcHash']
            except Exception as e:  # noqa: BLE001
                fail += 1
                failures.append({'id': iid, 'error': str(e)[:120]})
            finally:
                if path and os.path.exists(path):
                    os.remove(path)
            if (ok + fail) % 100 == 0:
                print(f'  {ok + fail}/{len(todo)} ok={ok} fail={fail}', flush=True)

    if args.upload and done:
        from lib import r2
        prefix = 'meta/clean-map'
        key = f'{prefix}/shard-{args.shard:02d}.json.gz'
        existing = {}
        try:
            if r2.exists(key):
                existing = r2.get_json_gz(key)
        except Exception:  # noqa: BLE001
            pass
        existing.update(done)
        r2.put_json_gz(key, existing)
    elif args.local_out:
        local = os.path.join(args.work_dir, 'clean-map.json')
        existing = json.load(open(local, encoding='utf-8')) if os.path.exists(local) else {}
        existing.update(done)
        json.dump(existing, open(local, 'w', encoding='utf-8'), ensure_ascii=False)

    for f in failures[:3]:
        print('  FAIL', f['id'], f['error'], flush=True)
    write_summary(args, {'ok': ok, 'fail': fail, 'skip': skip, 'todo': len(todo),
                         'failures': failures[:20]})
    print(f'CLEAN shard={args.shard} todo={len(todo)} ok={ok} fail={fail} skip={skip}')
    return 0


def is_over_capacity(r2, max_gb):
    try:
        key = 'meta/capacity.json'
        if not r2.exists(key):
            return False
        used = float(r2.get_json_gz(key).get('coversBytes') or 0)
        return used / 1e9 > max_gb
    except Exception:  # noqa: BLE001
        return False


def write_summary(args, payload):
    path = os.path.join(args.work_dir, f'clean-{args.shard:02d}.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    sys.exit(main())

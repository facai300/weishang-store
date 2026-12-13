#!/usr/bin/env python3
"""Translate every unique product title into one language, incrementally."""
import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import translate  # noqa: E402
from lib import vision_candidates  # noqa: E402
from lib.classify import is_non_product  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lang', required=True)
    ap.add_argument('--sources', default='muzi')
    ap.add_argument('--batch', type=int, default=20)
    ap.add_argument('--max-batches', type=int, default=0)
    ap.add_argument('--deadline', type=int, default=0)
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--work-dir', default=os.path.join(ROOT, '.work'))
    args = ap.parse_args()

    if not translate.enabled():
        print('TRANSLATE skipped (no ZHIPU_API_KEY)', flush=True)
        return 0
    if args.lang not in translate.LANGS:
        print(f'unsupported lang {args.lang}')
        return 2

    titles = {}
    for sid in [x.strip() for x in args.sources.split(',') if x.strip()]:
        items, _tags = vision_candidates.load_raw(sid, args.work_dir)
        for it in items:
            title = (it.get('title') or '').strip()
            if not title or is_non_product(title):
                continue
            titles.setdefault(translate.title_hash(title), title)
    print(f'source titles={len(titles)}', flush=True)

    index = translate.load_index(args.lang)
    bad = [h for h, v in index.items() if not translate.valid(args.lang, v)]
    for h in bad:
        index.pop(h, None)
    if bad:
        print(f'purged invalid translations={len(bad)}', flush=True)
    missing = [(h, t) for h, t in titles.items() if h not in index]
    print(f'lang={args.lang} cached={len(index)} missing={len(missing)}', flush=True)

    started = time.time()
    lock = threading.Lock()
    state = {'done': 0, 'stop': False}
    batches = [missing[n:n + args.batch] for n in range(0, len(missing), args.batch)]
    if args.max_batches:
        batches = batches[:args.max_batches]

    def work(chunk):
        if state['stop'] or translate.blocked():
            state['stop'] = True
            return
        if args.deadline and time.time() - started > args.deadline:
            state['stop'] = True
            return
        out = translate.translate_batch(args.lang, [t[:400] for _, t in chunk], None)
        if out is None:
            return
        if any(any('\u4e00' <= ch <= '\u9fff' for ch in v) for v in out):
            return  # model answered in Chinese; retry in a later run
        with lock:
            for (h, _t), val in zip(chunk, out):
                index[h] = val
            state['done'] += 1
            if state['done'] % 20 == 0:
                translate.save_index(args.lang, index)
                print(f"  {args.lang}: batches={state['done']} cached={len(index)}", flush=True)

    try:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            list(ex.map(work, batches))
    except PermissionError:
        print('provider rejected the key (quota or payment); stopping', flush=True)
    done = state['done']
    translate.save_index(args.lang, index)
    print(json.dumps({'lang': args.lang, 'cached': len(index), 'batches': done,
                      'seconds': int(time.time() - started)}))
    return 0


if __name__ == '__main__':
    sys.exit(main())

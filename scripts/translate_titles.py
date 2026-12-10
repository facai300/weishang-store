#!/usr/bin/env python3
"""Translate every unique product title into one language, incrementally."""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import translate  # noqa: E402
from lib import vision_candidates  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lang', required=True)
    ap.add_argument('--sources', default='muzi')
    ap.add_argument('--batch', type=int, default=20)
    ap.add_argument('--max-batches', type=int, default=0)
    ap.add_argument('--deadline', type=int, default=0)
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
            if not title:
                continue
            titles.setdefault(translate.title_hash(title), title)
    print(f'source titles={len(titles)}', flush=True)

    index = translate.load_index(args.lang)
    missing = [(h, t) for h, t in titles.items() if h not in index]
    print(f'lang={args.lang} cached={len(index)} missing={len(missing)}', flush=True)

    started = time.time()
    done = 0
    for n in range(0, len(missing), args.batch):
        if args.max_batches and done >= args.max_batches:
            break
        if args.deadline and time.time() - started > args.deadline:
            print('deadline reached', flush=True)
            break
        chunk = missing[n:n + args.batch]
        out = translate.translate_batch(args.lang, [t for _, t in chunk], None)
        if out is None:
            continue
        for (h, _t), val in zip(chunk, out):
            index[h] = val
        done += 1
        if done % 50 == 0:
            translate.save_index(args.lang, index)
            print(f'  {args.lang}: batches={done} cached={len(index)}', flush=True)
    translate.save_index(args.lang, index)
    print(json.dumps({'lang': args.lang, 'cached': len(index), 'batches': done,
                      'seconds': int(time.time() - started)}))
    return 0


if __name__ == '__main__':
    sys.exit(main())

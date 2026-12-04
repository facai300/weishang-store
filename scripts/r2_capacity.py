#!/usr/bin/env python3
"""Measure actual R2 cover usage and record it for the cleaning guard."""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import r2  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prefix', default='covers/')
    ap.add_argument('--warn-gb', type=float, default=9.0)
    ap.add_argument('--hard-gb', type=float, default=9.5)
    ap.add_argument('--todo', type=int, default=0)
    ap.add_argument('--avg-bytes', type=int, default=22000)
    ap.add_argument('--json-out', default='')
    args = ap.parse_args()

    total = count = 0
    for _, size in r2.list_prefix(args.prefix):
        total += size
        count += 1
    projected = total + args.todo * args.avg_bytes
    payload = {'coversBytes': total, 'objects': count,
               'projectedBytes': projected, 'todo': args.todo,
               'generatedAt': __import__('datetime').datetime.now(
                   __import__('datetime').UTC).isoformat().replace('+00:00', 'Z')}
    r2.put_json_gz('meta/capacity.json', payload)
    if args.json_out:
        json.dump(payload, open(args.json_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    gb = total / 1e9
    pgb = projected / 1e9
    print(f'CAPACITY objects={count} used={gb:.2f}GB projected={pgb:.2f}GB '
          f'warn={args.warn_gb} hard={args.hard_gb}')
    if pgb > args.hard_gb:
        print('CAPACITY HARD LIMIT')
        return 1
    if pgb > args.warn_gb:
        print('CAPACITY WARN')
    return 0


if __name__ == '__main__':
    sys.exit(main())

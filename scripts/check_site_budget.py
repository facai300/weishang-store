#!/usr/bin/env python3
"""Fail the build when dist/ would exceed Cloudflare Pages limits."""
import argparse
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dist', default='dist')
    ap.add_argument('--max-files', type=int, default=19000)
    ap.add_argument('--max-total-mb', type=float, default=300)
    ap.add_argument('--max-file-mib', type=float, default=24)
    ap.add_argument('--forbid', action='append', default=[])
    ap.add_argument('--forbid-dir', action='append', default=[])
    args = ap.parse_args()

    files, total, biggest = 0, 0, ('', 0)
    bad = []
    for root, _, names in os.walk(args.dist):
        for n in names:
            p = os.path.join(root, n)
            rel = os.path.relpath(p, args.dist)
            size = os.path.getsize(p)
            files += 1
            total += size
            if size > biggest[1]:
                biggest = (rel, size)
            for f in args.forbid:
                if rel.replace(os.sep, '/') == f:
                    bad.append(f'forbidden file {rel}')
            for d in args.forbid_dir:
                if rel.replace(os.sep, '/').startswith(d.rstrip('/') + '/'):
                    bad.append(f'forbidden dir {rel}')
    total_mb = total / 1e6
    print(f'BUDGET files={files} total={total_mb:.1f}MB largest={biggest[0]} {biggest[1] / 1e6:.2f}MB')
    failures = list(bad)
    if files > args.max_files:
        failures.append(f'files {files} > {args.max_files}')
    if total_mb > args.max_total_mb:
        failures.append(f'total {total_mb:.1f}MB > {args.max_total_mb}MB')
    if biggest[1] / 1024 / 1024 > args.max_file_mib:
        failures.append(f'largest {biggest[1] / 1e6:.1f}MB > {args.max_file_mib}MiB')
    for f in failures:
        print('FAIL', f)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())

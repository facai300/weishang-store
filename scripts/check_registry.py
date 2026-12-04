#!/usr/bin/env python3
"""Validate data/brands.json (v2) for consistency.

Usage:
  python3 scripts/check_registry.py --check
  python3 scripts/check_registry.py --sync-aliases
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'data', 'brands.json')


def load():
    with open(PATH, encoding='utf-8') as f:
        return json.load(f)


def validate(data):
    errors, warnings = [], []
    aliases = {k.lower(): v for k, v in (data.get('aliases') or {}).items()}
    brands = data.get('brands') or {}
    ambiguous = data.get('ambiguous') or {}
    generic = {x.lower() for x in (data.get('generic') or [])}

    if not brands:
        warnings.append('registry has no "brands" section; v1 mode')

    seen_codes = {}
    for name, meta in brands.items():
        if not meta.get('display'):
            errors.append(f'{name}: missing display')
        for alias in meta.get('aliases') or []:
            low = alias.lower()
            if low in aliases and aliases[low] != name:
                errors.append(f'{name}: alias "{alias}" maps to {aliases[low]}')
            elif low not in aliases:
                errors.append(f'{name}: alias "{alias}" missing from top-level aliases')
        for code in meta.get('codes') or []:
            up = code.upper()
            if len(up) > 5:
                errors.append(f'{name}: code "{code}" longer than 5 chars')
            if up in seen_codes and seen_codes[up] != name:
                errors.append(f'code "{code}" maps to both {seen_codes[up]} and {name}')
            seen_codes[up] = name
        for sec in meta.get('sections') or []:
            if sec not in ('footwear', 'clothing', 'bags', 'watches', 'accessories', 'belts'):
                errors.append(f'{name}: unknown section "{sec}"')
        if meta.get('status') not in (None, 'active', 'probation', 'frozen', 'disabled'):
            errors.append(f'{name}: bad status "{meta.get("status")}"')

    for alias, canon in aliases.items():
        if brands and canon not in brands:
            errors.append(f'alias "{alias}" -> unknown brand "{canon}"')
        if alias in generic:
            errors.append(f'alias "{alias}" is also in generic list')

    for token, spec in ambiguous.items():
        cands = spec.get('candidates') or []
        if not cands:
            errors.append(f'ambiguous "{token}": no candidates')
        for c in cands:
            if brands and c not in brands:
                errors.append(f'ambiguous "{token}": unknown candidate "{c}"')
        default = spec.get('default')
        if default and default not in cands:
            errors.append(f'ambiguous "{token}": default "{default}" not in candidates')
        if not default and not spec.get('require_context'):
            errors.append(f'ambiguous "{token}": needs default or require_context')
        if token in seen_codes:
            errors.append(f'ambiguous "{token}" duplicates a brand code')

    for nick, canon in (data.get('nicknames') or {}).items():
        if brands and canon not in brands:
            errors.append(f'nickname "{nick}" -> unknown brand "{canon}"')

    return errors, warnings, len(brands), len(aliases), len(seen_codes)


def sync_aliases(data):
    """Regenerate top-level aliases from brands metadata, preserving legacy keys."""
    aliases = dict(data.get('aliases') or {})
    for name, meta in (data.get('brands') or {}).items():
        aliases.setdefault(name.lower(), name)
        for alias in meta.get('aliases') or []:
            aliases[alias.lower()] = name
    data['aliases'] = dict(sorted(aliases.items()))
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--sync-aliases', action='store_true')
    args = ap.parse_args()

    data = load()
    if args.sync_aliases:
        data = sync_aliases(data)
        with open(PATH, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
        print('REGISTRY synced aliases')

    errors, warnings, nb, na, nc = validate(data)
    for w in warnings:
        print('WARN', w)
    for e in errors:
        print('ERROR', e)
    print(f'REGISTRY brands={nb} aliases={na} codes={nc} errors={len(errors)} warnings={len(warnings)}')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())

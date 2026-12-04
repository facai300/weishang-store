"""Brand registry: canonical names, aliases, codes, matching and resolution.

Registry v2 (data/brands.json) keeps the legacy top-level ``aliases`` map so
``normalize_catalog.py`` keeps working, and adds rich ``brands`` metadata.
Matching is context aware: short codes only count in a tag name or in the
head window of a title (after the seller's price code), never in body text.
"""
import json
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY_PATH = os.path.join(ROOT, 'data', 'brands.json')

# Evidence tiers. Higher wins; ties break on match length then priority.
TIER_TAG_ALIAS = 100
TIER_TAG_CODE = 98
TIER_TAG_NICKNAME = 100
TIER_HEAD_CODE = 95
TIER_HEAD_ALIAS = 92
TIER_HEAD_NICKNAME = 90
TIER_HEAD_AMBIGUOUS = 80
TIER_BODY_ALIAS = 65
TIER_BODY_SHORT = 30  # discarded by default

DEFAULT_HEAD_CHARS = 40
PRICE_RE = re.compile(r'[Pp]\d{2,5}[^ \t]*')


def normalize(text):
    """NFKC, strip emoji/pictographs, full-width punctuation, collapse spaces."""
    if not text:
        return ''
    t = unicodedata.normalize('NFKC', text)
    t = ''.join(ch for ch in t if not unicodedata.category(ch).startswith(('So', 'Sk', 'Cf')))
    t = t.replace('｜', '|').replace('—', '-').replace('–', '-')
    t = re.sub(r'[​-‏️]', '', t)
    return re.sub(r'\s+', ' ', t).strip()


def head_window(title, max_chars=DEFAULT_HEAD_CHARS):
    """Title prefix that carries the seller's brand/price code.

    Stops at the first emoji/symbol, pipe, newline or long run of decoration.
    """
    t = normalize(title)
    cut = len(t)
    for mark in ('|', '｜', '\n'):
        i = t.find(mark)
        if 0 <= i < cut:
            cut = i
    # decorative runs like "🔥🔥", "⚠️⚠️", "✨✨"
    m = re.search(r'[^\w\s一-鿿&.\-+]{2,}', t)
    if m and m.start() < cut:
        cut = m.start()
    t = t[:cut]
    price = PRICE_RE.search(t)
    if price:
        # keep the token right after the price code, drop the rest of the head
        after = t[price.end():].strip()
        code = after.split(' ')[0] if after else ''
        return f'{t[:price.start()]}{price.group(0)} {code}'.strip()[:max_chars]
    return t[:max_chars]


def _is_ascii(s):
    return all(ord(c) < 128 for c in s)


def _alias_regex(alias):
    if not _is_ascii(alias):
        return None
    # Long aliases are distinctive enough to sit next to digits ("175Gucci",
    # "Chanel25"); short ones still need a hard boundary.
    if len(alias) >= 4:
        return re.compile(r'(?<![a-z])' + re.escape(alias) + r'(?![a-z])')
    return re.compile(r'(?<![a-z0-9])' + re.escape(alias) + r'(?![a-z0-9])')


class Registry:
    def __init__(self, data):
        self.data = data
        self.aliases = {k.lower(): v for k, v in (data.get('aliases') or {}).items()}
        self.brands = data.get('brands') or {}
        self.ambiguous = {k.upper(): v for k, v in (data.get('ambiguous') or {}).items()}
        self.nicknames = {k: v for k, v in (data.get('nicknames') or {}).items()}
        self.generic = {x.lower() for x in (data.get('generic') or [])}
        self.defaults = data.get('defaults') or {}
        self.head_chars = int(self.defaults.get('head_chars') or DEFAULT_HEAD_CHARS)

        self.code_map = {}
        for name, meta in self.brands.items():
            for code in meta.get('codes') or []:
                self.code_map[code.upper()] = name
        self._alias_res = [(a, v, _alias_regex(a)) for a, v in self.aliases.items()]
        self._nick_res = [(k, v) for k, v in self.nicknames.items()]

    # -- lookups -----------------------------------------------------------
    def canonical(self, name):
        if not name:
            return ''
        if name in self.brands:
            return name
        low = name.strip().lower()
        if low in self.aliases:
            return self.aliases[low]
        for alias, canon, rx in self._alias_res:
            if rx and rx.search(low):
                return canon
        return ''

    def priority(self, name):
        return int((self.brands.get(name) or {}).get('priority') or 50)

    def status(self, name):
        return (self.brands.get(name) or {}).get('status') or 'active'

    def sections(self, name):
        return set((self.brands.get(name) or {}).get('sections') or [])

    # -- matching ----------------------------------------------------------
    def _alias_hits(self, text, window=None):
        """Return [(canonical, matched_alias)] longest alias first, no overlaps."""
        low = text.lower()
        found = []
        for alias, canon, rx in self._alias_res:
            if rx:
                if rx.search(low):
                    found.append((canon, alias, len(alias)))
            elif alias in low:
                found.append((canon, alias, len(alias)))
        found.sort(key=lambda x: -x[2])
        out, seen_pos = [], set()
        for canon, alias, ln in found:
            if alias in seen_pos:
                continue
            seen_pos.add(alias)
            out.append((canon, alias))
        return out

    def _nick_hits(self, text):
        low = text.lower()
        return [(canon, nick) for nick, canon in self._nick_res if nick.lower() in low]

    def _code_hits(self, text):
        tokens = re.findall(r'[A-Za-z][A-Za-z&.\-]{1,9}', text)
        out = []
        for tok in tokens:
            up = tok.upper().rstrip('.,-')
            if up in self.code_map:
                out.append((self.code_map[up], tok))
            elif up in self.ambiguous:
                spec = self.ambiguous[up]
                ctx = [c.lower() for c in (spec.get('require_context') or [])]
                low = text.lower()
                candidates = spec.get('candidates') or []
                default = spec.get('default') or (candidates or [None])[0]
                if ctx and any(c in low for c in ctx):
                    # context overrides the default (AJ -> Air Jordan when "乔丹"/"air jordan")
                    default = next((c for c in candidates if c.lower() in low), candidates[-1] if candidates else default)
                if default:
                    out.append((default, tok))
        return out

    def match_tag(self, tag_name):
        """Brand evidence from a seller tag name (highest trust)."""
        text = normalize(tag_name)
        if not text:
            return None
        hits = []
        for canon, alias in self._alias_hits(text):
            if len(alias) <= 2 and _is_ascii(alias):
                # two-letter aliases only when they are a standalone token
                if not re.search(r'(?<![a-z0-9])' + re.escape(alias) + r'(?![a-z0-9])', text.lower()):
                    continue
            hits.append(dict(brand=canon, rule='tag_alias', tier=TIER_TAG_ALIAS,
                             confidence=0.99, matched=alias, context='tag'))
        for canon, nick in self._nick_hits(text):
            hits.append(dict(brand=canon, rule='tag_nickname', tier=TIER_TAG_NICKNAME,
                             confidence=0.97, matched=nick, context='tag'))
        for canon, code in self._code_hits(text):
            hits.append(dict(brand=canon, rule='tag_code', tier=TIER_TAG_CODE,
                             confidence=0.95, matched=code, context='tag'))
        return self.resolve(hits)

    def match_text(self, title, source='', section=''):
        """Brand evidence from a product title (head codes first, body last)."""
        head = head_window(title, self.head_chars)
        hits = []
        for canon, code in self._code_hits(head):
            amb = self.ambiguous.get(code.upper())
            tier = TIER_HEAD_AMBIGUOUS if amb else TIER_HEAD_CODE
            conf = 0.80 if amb else 0.95
            hits.append(dict(brand=canon, rule='head_code', tier=tier, confidence=conf,
                             matched=code, context='head'))
        for canon, alias in self._alias_hits(head):
            hits.append(dict(brand=canon, rule='head_alias', tier=TIER_HEAD_ALIAS,
                             confidence=0.93, matched=alias, context='head'))
        for canon, nick in self._nick_hits(head):
            hits.append(dict(brand=canon, rule='head_nickname', tier=TIER_HEAD_NICKNAME,
                             confidence=0.90, matched=nick, context='head'))
        if not hits:
            body = normalize(title)
            for canon, alias in self._alias_hits(body):
                if len(alias) >= 5 or not _is_ascii(alias):
                    hits.append(dict(brand=canon, rule='body_alias', tier=TIER_BODY_ALIAS,
                                     confidence=0.65, matched=alias, context='body'))
            for canon, nick in self._nick_hits(body):
                if len(nick) >= 2:
                    hits.append(dict(brand=canon, rule='body_nickname', tier=TIER_BODY_ALIAS,
                                     confidence=0.6, matched=nick, context='body'))
        return self.resolve(hits, section=section)

    def resolve(self, hits, section=''):
        """Pick the strongest consistent hit; never guess across conflicting brands."""
        hits = [h for h in hits if not self._generic_brand(h['brand'])]
        if not hits:
            return None
        if section:
            filtered = []
            for h in hits:
                secs = self.sections(h['brand'])
                if secs and section not in secs and h['tier'] < TIER_HEAD_ALIAS:
                    continue
                filtered.append(h)
            hits = filtered or hits
        hits.sort(key=lambda h: (-h['tier'], -len(str(h['matched'])),
                                 -self.priority(h['brand'])))
        top = hits[0]
        others = [h for h in hits[1:] if h['brand'] != top['brand']]
        out = dict(top)
        out['candidates'] = [dict(brand=h['brand'], tier=h['tier'], matched=h['matched'],
                                  rule=h['rule']) for h in hits[1:3]]
        out['conflict'] = bool(others and others[0]['tier'] >= TIER_HEAD_ALIAS)
        if out['conflict']:
            out['confidence'] = min(out['confidence'], 0.7)
        return out

    def _generic_brand(self, name):
        return name.lower() in self.generic


_registry = None


def load_registry(path=None):
    global _registry
    if _registry is None or path:
        with open(path or REGISTRY_PATH, encoding='utf-8') as f:
            _registry = Registry(json.load(f))
    return _registry


def brand_of(title, source='', section=''):
    """Backwards-compatible helper used by existing scripts."""
    hit = load_registry().match_text(title, source=source, section=section)
    return hit['brand'] if hit else ''

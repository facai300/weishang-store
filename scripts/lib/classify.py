import json
import os
import re

from .brands import load_registry

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CLOTHING_TYPES = [
    ('jeans', 'Jeans', re.compile(r'牛仔|JEANS|DENIM', re.I)),
    ('shorts', 'Shorts', re.compile(r'短裤|SHORTS', re.I)),
    ('down', 'Down Jacket', re.compile(r'羽绒|棉服|DOWN', re.I)),
    ('jacket', 'Jacket', re.compile(r'夹克|外套|JACKET', re.I)),
    ('hoodie', 'Hoodie', re.compile(r'卫衣|HOODIE', re.I)),
    ('sweater', 'Sweater', re.compile(r'毛衣|针织|SWEATER|KNIT', re.I)),
    ('shirt', 'Shirt', re.compile(r'衬衫|衬衣|SHIRT', re.I)),
    ('tshirt', 'T-Shirt', re.compile(r'短袖|T恤|T-SHIRT|TEE', re.I)),
    ('polo', 'Polo', re.compile(r'POLO', re.I)),
    ('suit', 'Suit', re.compile(r'西装|西服|套装|SUIT', re.I)),
    ('vest', 'Waistcoat', re.compile(r'马甲|背心|VEST|WAISTCOAT', re.I)),
    ('windbreaker', 'Windbreaker', re.compile(r'冲锋衣|WIND\s*BREAKER', re.I)),
    ('women', 'Women', re.compile(r'女装|LADIES', re.I)),
    ('kids', 'Kids', re.compile(r'童装|CHILDREN', re.I)),
    ('pants', 'Pants', re.compile(r'休闲裤|西裤|长裤|裤', re.I)),
]
BELT_RE = re.compile(r'皮带|腰带|BELT|带扣|双G|双C|V扣', re.I)
COLLAGE_RE = re.compile(r'组合图|下单图|集合图|当季爆款色|^2色|^3色|^2\.5$|^4\.0|^3\.5|^2\.5')


def brand_of(title, source='', section=''):
    """Brand from title using the shared registry (head codes first)."""
    hit = load_registry().match_text(title, source=source, section=section)
    return hit['brand'] if hit else ''


def brand_evidence(title, source='', section=''):
    return load_registry().match_text(title, source=source, section=section)


def brand_of_tag(tag_name):
    hit = load_registry().match_tag(tag_name)
    return hit['brand'] if hit else ''


def clothing_type(title, source='', section='clothing'):
    for key, name, rx in CLOTHING_TYPES:
        if rx.search(title):
            return key, name, brand_of(title, source=source, section=section)
    return None


def belt_brand(title):
    return brand_of(title, source='belts', section='belts')


def is_belt_product(title, brand_required=False):
    t = (title or '').strip()
    if not t or COLLAGE_RE.search(t):
        return False
    if brand_required and not belt_brand(t):
        return False
    return bool(BELT_RE.search(t))

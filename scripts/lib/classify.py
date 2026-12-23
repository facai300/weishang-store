import json
import os
import re

from .brands import load_registry

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CLOTHING_TYPES = [
    ('windbreaker', 'Windbreaker冲锋衣', re.compile(r'冲锋衣|WIND\s*BREAKER', re.I)),
    ('vest', 'Waistcoat马甲', re.compile(r'马甲|背心|VEST|WAISTCOAT', re.I)),
    ('polo', 'Polo shirt polo衫', re.compile(r'POLO', re.I)),
    ('hoodie', 'hoodie 卫衣', re.compile(r'卫衣|HOODIE', re.I)),
    ('sweater', 'Sweater毛衣', re.compile(r'毛衣|针织|SWEATER|KNIT', re.I)),
    ('shirt', 'Shirt 衬衫', re.compile(r'衬衫|衬衣|SHIRT', re.I)),
    ('tshirt', 'Short sleeves短袖', re.compile(r'短袖|T恤|T-SHIRT|TEE', re.I)),
    ('suit', 'Suit套装', re.compile(r'西装|西服|套装|SUIT', re.I)),
    ('dress', 'Dresses 连衣裙', re.compile(r'连衣裙|裙子|DRESS', re.I)),
    ('skirt', 'Skirts 半身裙', re.compile(r'半身裙|短裙|半裙|SKIRT', re.I)),
    ('coat', 'Coats 大衣', re.compile(r'大衣|风衣|COAT|PARKA', re.I)),
    ('shorts', 'Shorts短裤', re.compile(r'短裤|SHORTS', re.I)),
    ('down', 'Down jacket 羽绒服', re.compile(r'羽绒|棉服|DOWN', re.I)),
    ('jeans', 'Jeans牛仔裤', re.compile(r'牛仔|JEANS|DENIM', re.I)),
    ('jacket', 'Jacket夹克', re.compile(r'夹克|外套|JACKET', re.I)),
    ('pants', 'Casual pants休闲裤', re.compile(r'休闲裤|西裤|长裤|裤', re.I)),
    ('women', 'Women', re.compile(r'女装|LADIES', re.I)),
    ('kids', 'Kids', re.compile(r'童装|CHILDREN', re.I)),
]

TYPE_LEAF = {key: name for key, name, _ in CLOTHING_TYPES}
BELT_RE = re.compile(r'皮带|腰带|BELT|带扣|双G|双C|V扣', re.I)
NON_PRODUCT_RE = re.compile(
    r'发货实拍|出货实拍|发货视频|出货视频|视频|物流|快递单|单号|打包视频|仓库实拍|'
    r'下单图|组合图|二维码|加微信|招代理|尺码表|码数表|聊天记录|截图|'
    r'\blivraison\b|\bconsegna\b|\blieferung\b|\bentrega\b|\benv[ií]o\b|\bversand\b|'
    r'\bdelivery\b|\bshipping\b|\btracking\b|^\s*20\d\d-\d\d-\d\d',
    re.I)
COLLAGE_RE = re.compile(r'组合图|下单图|集合图|当季爆款色|^2色|^3色|^2\.5$|^4\.0|^3\.5|^2\.5')


def is_non_product(title):
    return bool(NON_PRODUCT_RE.search(title or ''))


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

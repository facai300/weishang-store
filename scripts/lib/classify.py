import json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ALIASES = {k.lower(): v for k, v in json.load(open(os.path.join(ROOT, 'data', 'brands.json')))['aliases'].items()}

BRANDS = [
    ('Loro Piana', [r'LORO\s*PIANA', r'诺悠翩雅', r'\bLP\b']),
    ('Brunello Cucinelli', [r'BRUNELLO', r'布鲁内罗', r'\bBC\b']),
    ('Bottega Veneta', [r'BOTTEGA', r'葆蝶', r'\bBV\b']),
    ('Burberry', [r'BURBERRY', r'BURB', r'巴宝莉', r'巴宝利', r'\bBBR\b']),
    ('Givenchy', [r'GIVENCHY', r'纪梵希', r'\bGVC\b']),
    ('Moncler', [r'MONCLER', r'蒙口', r'\bMON\b']),
    ('Ferragamo', [r'FERRAGAMO', r'菲拉格慕', r'\bFG\b']),
    ('Dolce & Gabbana', [r'DOLCE', r'D&G', r'杜嘉班纳', r'\bDG\b']),
    ('Thom Browne', [r'THOM\s*BROWNE', r'汤姆布朗', r'\bTB\b']),
    ('Stone Island', [r'STONE\s*ISLAND', r'石头岛', r'\bSTO\b']),
    ('Versace', [r'VERSACE', r'范思哲', r'\bVER\b']),
    ('Valentino', [r'VALENTINO', r'华伦天奴', r'\bVLTN\b']),
    ('YSL', [r'SAINT\s*LAURENT', r'圣罗兰', r'\bYSL\b']),
    ('Tom Ford', [r'TOM\s*FORD', r'汤姆福特', r'\bTF\b']),
    ('Z Zegna', [r'Z\s*ZEGNA', r'\bZZ\b', r'\bZz\b']),
    ('Zegna', [r'ZEGNA', r'杰尼亚']),
    ('Hermes', [r'HERMES', r'爱马仕', r'\bHER\b']),
    ('LV', [r'LOUIS\s*VUITTON', r'路易威登', r'\bLV\b']),
    ('Dior', [r'DIOR', r'迪奥', r'\bCD\b', r'\bDIO\b']),
    ('Prada', [r'PRADA', r'普拉达', r'PRAD', r'\bPD\b', r'PR~']),
    ('Fendi', [r'FENDI', r'芬迪', r'\bFD\b']),
    ('Loewe', [r'LOEWE', r'罗意威', r'\bLOE\b']),
    ('Gucci', [r'GUCCI', r'GUCC', r'古驰', r'\bGUC\b', r'双G', r'\bGG\b']),
    ('Celine', [r'CELINE', r'赛琳']),
    ('Ralph Lauren', [r'RAH\s*LAUREN', r'RALPH\s*LAUREN']),
    ('Amiri', [r'AMIRI', r'爱美丽', r'\bAMI\b']),
    ('Boss', [r'\bBOSS\b']),
    ('Armani', [r'ARMANI', r'阿玛尼', r'\bAJ\b']),
    ('Chanel', [r'CHANEL', r'香奈儿', r'小香', r'香家', r'双C']),
]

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


def brand_of(title):
    ascii_only = re.sub(r'[^\x00-\x7F]+', ' ', title.upper())
    for name, pats in BRANDS:
        for p in pats:
            if re.search(p, ascii_only) or re.search(p, title):
                return name
    return ''


def clothing_type(title):
    for key, name, rx in CLOTHING_TYPES:
        if rx.search(title):
            brand = '' if key == 'jeans' else brand_of(title)
            return key, name, brand
    return None


def belt_brand(title):
    return brand_of(title)


def is_belt_product(title):
    t = title.strip()
    if not t or COLLAGE_RE.search(t):
        return False
    return bool(brand_of(t)) and bool(BELT_RE.search(t))

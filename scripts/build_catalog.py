import json, os, re, io, shutil, urllib.request
from collections import Counter
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get('P0_SRC') or '/home/erpao/1/p0-vision'
OUT = os.environ.get('OUT_DIR') or os.path.join(ROOT, 'public')
IMG = os.path.join(OUT, 'images')
CAT = os.path.join(OUT, 'catalog')
os.makedirs(IMG, exist_ok=True)
os.makedirs(CAT, exist_ok=True)

BRAND_PATTERNS = [
    ('LV', r'\bLV\b|路易威登|Louis Vuitton|驴家|L桃心|L双排|L经典'),
    ('Chanel', r'Chanel|CHANEL|香奈儿|小香'),
    ('Gucci', r'Gucci|GUCCI|古奇|古驰|大G|大g|\bGG\b'),
    ('Burberry', r'Burberry|BURBERRY|巴宝莉|博柏利'),
    ('Dior', r'Dior|DIOR|迪奥'),
    ('Hermes', r'Hermes|HERMES|爱马仕'),
    ('Loewe', r'Loewe|LOEWE|罗意威'),
    ('Prada', r'Prada|PRADA|普拉达'),
    ('Celine', r'Celine|CELINE|思琳|赛琳'),
    ('Fendi', r'Fendi|FENDI|芬迪'),
    ('Coach', r'Coach|COACH|蔻驰'),
    ('MiuMiu', r'MiuMiu|miumiu|缪缪'),
    ('Moncler', r'Moncler|蒙口'),
    ('Acne', r'Acne|ACNE'),
    ('MaxMara', r'MaxMara|Max Mara'),
    ('LoroPiana', r'Loro Piana|诺悠翩雅'),
    ('Versace', r'Versace|范思哲'),
    ('Cartier', r'Cartier|卡地亚'),
    ('Balenciaga', r'Balenciaga|巴黎世家'),
]

TYPE_RULES = [
    ('scarf', r'围巾|披肩|飘带|围脖'),
    ('glasses', r'眼镜|墨镜|太阳镜'),
    ('jewelry', r'首饰|项链|手链|手镯|戒指|耳环|耳钉|胸针|jewelry|necklace|bracelet|earring'),
    ('hat', r'帽子|毛线帽|棒球帽|针织帽'),
    ('blanket', r'毯|抱枕'),
    ('bag', r'包(?!装)|袋(?!装)|双肩|手拿|公文'),
    ('clothing', r'大衣|外套|毛衣|卫衣|衬衫|短袖|T恤|裤|裙|西装|套装|马甲|羽绒|夹克|风衣|针织衫'),
    ('shoes', r'鞋|靴'),
    ('watch', r'腕表|手表|表(?!示|格)'),
]
TYPE_LABEL = {
    'scarf': '围巾', 'glasses': '眼镜', 'hat': '帽子', 'blanket': '毯子',
    'jewelry': '首饰', 'bag': '包', 'clothing': '服装', 'shoes': '鞋', 'watch': '腕表', 'other': '其他',
}
SECTION_OF = {
    'bag': 'bags', 'clothing': 'clothing', 'shoes': 'footwear', 'watch': 'watches',
}
SECTION_NAME = {'bags': 'Bags', 'clothing': 'Clothing', 'footwear': 'Footwear', 'watches': 'Watches', 'accessories': 'Accessories'}
ALLOWED_BY_SOURCE = {
    '菲梵高端包包': {'bag', 'scarf', 'glasses', 'jewelry', 'clothing', 'hat', 'blanket'},
    '法拉眼镜·围巾批发': {'scarf', 'glasses', 'hat', 'blanket', 'jewelry'},
}
CHUNK = 50

CLEAN_PATH = os.path.join(CAT, 'clean-map.json')
CLEAN = json.load(open(CLEAN_PATH)) if os.path.exists(CLEAN_PATH) else {}

def slug(s): return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'other'
def brand_from_title(t):
    for name, pat in BRAND_PATTERNS:
        if re.search(pat, t, re.I): return name
    return ''
def type_from_title(t):
    for name, pat in TYPE_RULES:
        if re.search(pat, t): return name
    return ''

items = []
def load_img(src):
    if str(src).startswith('http'):
        req = urllib.request.Request(str(src), headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.szwego.com/'})
        with urllib.request.urlopen(req, timeout=30) as r:
            return Image.open(io.BytesIO(r.read())).convert('RGB')
    return Image.open(src).convert('RGB')

def hd(url):
    if not isinstance(url, str): return ''
    return re.sub(r'!320x320r', '!1080x1080r', url)

def add_item(id, title, img_srcs, section, leaf, leaf_name, brand, type_, source, description=None):
    images = []
    for k, src in enumerate((img_srcs or [])[:5]):
        dst = os.path.join(IMG, f'{id}-{k}.jpg')
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            images.append(f'images/{id}-{k}.jpg')
            continue
        try:
            im = load_img(src)
            im.thumbnail((640, 640))
            im.save(dst, quality=85, optimize=True)
            images.append(f'images/{id}-{k}.jpg')
        except Exception as e:
            print('img fail', str(src)[:80], e)
    if not images:
        return
    gallery = [hd(u) for u in (img_srcs or [])[:10] if isinstance(u, str)]
    clean = (CLEAN.get(id) or {}).get('path', '')
    items.append({
        'id': id, 'title': title, 'titleShort': title[:80],
        'description': description or title,
        'image': images[0], 'images': images,
        'cleanImage': clean,
        'galleryImages': gallery or images,
        'detailImages': gallery or images,
        'section': section, 'leaf': leaf, 'leafName': leaf_name,
        'brand': brand, 'type': type_, 'source': source, 'price': None,
    })

# 1) 菲梵 LV 包（跳过 000 二维码广告）
s2 = json.load(open(os.path.join(SRC, 'sample2.json')))
for n, x in enumerate(s2):
    if x['i'] == 0: continue
    add_item(f'lv-{n:03d}', f'LV 手袋 · 编号 {n + 1:03d}',
             x.get('imgs') or [os.path.join(SRC, 'images2', f"{x['i']:03d}.jpg")],
             'bags', 'bags-lv', 'LV', 'LV', 'bag', '菲梵高端包包')

# 2) 法拉：标题规则优先，GLM 仅兜底
s3 = json.load(open(os.path.join(SRC, 'sample3.json')))
pl = {r['i']: r for r in json.load(open(os.path.join(SRC, 'placement3/placement.json')))}
for x in s3:
    i = x['i']
    r = pl.get(i, {})
    if r.get('position') == 'filter':
        continue
    title = (x['title'] or '').replace('\n', ' ').strip()
    glm_type = r.get('pred_type') or 'other'
    glm_brand = r.get('pred_brand') or ''
    if glm_brand in ('unknown', 'other'):
        glm_brand = ''
    ty = type_from_title(title) or glm_type
    if ty not in TYPE_LABEL: ty = 'other'
    # 审核池不保留：无类型/来源-品类不兼容直接丢弃
    if ty == 'other' or ty not in ALLOWED_BY_SOURCE['法拉眼镜·围巾批发']:
        continue
    br = brand_from_title(title) or glm_brand
    sec = SECTION_OF.get(ty, 'accessories')
    leaf = f'{sec}-{slug(br)}' if br else f'{sec}-{slug(ty)}'
    lname = br if br else TYPE_LABEL[ty]
    add_item(f'fa-{i:03d}', title or f'{lname} · {i:03d}',
             x.get('imgs') or [os.path.join(SRC, 'images3', f'{i:03d}.jpg')],
             sec, leaf, lname, br, ty, '法拉眼镜·围巾批发',
             description=(x.get('title') or title))

# 3) 品牌叶子 <3 件时，回退到类型叶子
counts = Counter(it['leaf'] for it in items)
for it in items:
    brand_leaf = f"{it['section']}-{slug(it['brand'])}" if it['brand'] else None
    if brand_leaf and it['leaf'] == brand_leaf and counts[it['leaf']] < 3:
        it['leaf'] = f"{it['section']}-{slug(it['type'])}"
        it['leafName'] = TYPE_LABEL[it['type']]

# 4) 类型叶子 <3 件时，归到“其他”（避免 1 件叶子）
counts = Counter(it['leaf'] for it in items)
for it in items:
    brand_leaf = f"{it['section']}-{slug(it['brand'])}" if it['brand'] else None
    if it['leaf'] != brand_leaf and counts[it['leaf']] < 3:
        it['leaf'] = f"{it['section']}-other"
        it['leafName'] = '其他'

# 5) 生成叶子 / manifest
leaves = {}
for it in items:
    leaves.setdefault(it['leaf'], {'id': it['leaf'], 'name': it['leafName'],
                                   'section': it['section'], 'items': []})['items'].append(it)

LEAVES_DIR = os.path.join(CAT, 'leaves')
if os.path.isdir(LEAVES_DIR):
    shutil.rmtree(LEAVES_DIR)
os.makedirs(LEAVES_DIR, exist_ok=True)
manifest = {
    'store': {
        'name': '精选货源',
        'subtitle': 'Bags · Clothing · Accessories',
        'contact': {'whatsapp': '', 'wechat': '', 'note': '请配置 WhatsApp/微信'},
        'totalItems': len(items),
    },
    'sections': [],
}
for sec in ['footwear', 'clothing', 'bags', 'watches', 'accessories']:
    sec_leaves = []
    for lid, l in leaves.items():
        if l['section'] != sec: continue
        its = l['items'][:5000]
        if len(its) < 3 and len(leaves) > 1:
            continue
        chunks = []
        for n in range(0, len(its), CHUNK):
            rel = f'catalog/leaves/{lid}-{n // CHUNK:03d}.json'
            json.dump({'items': its[n:n + CHUNK]}, open(os.path.join(OUT, rel), 'w'), ensure_ascii=False)
            chunks.append(rel)
        sec_leaves.append({'id': lid, 'name': l['name'], 'count': len(its),
                           'cover': its[0]['image'], 'coverClean': its[0].get('cleanImage', ''),
                           'chunks': chunks})
    if sec_leaves:
        sec_leaves.sort(key=lambda x: -x['count'])
        manifest['sections'].append({'id': sec, 'name': SECTION_NAME[sec], 'leaves': sec_leaves})

src = Counter(it['source'] for it in items)
manifest['sources'] = [{'name': k, 'count': v} for k, v in src.most_common()]
json.dump(manifest, open(os.path.join(CAT, 'manifest.json'), 'w'), ensure_ascii=False, indent=1)
json.dump(items, open(os.path.join(CAT, 'search-index.json'), 'w'), ensure_ascii=False)
print('items', len(items), 'leaves', len(leaves))
print([(s['name'], [(l['name'], l['count']) for l in s['leaves']]) for s in manifest['sections']])

"""GLM-4.6V-Flash vision classifier: garment type + brand.

Ported from the POC that measured 95.7% type top-1 and 89.8% precision on
high-confidence brands. Results are cached in R2 keyed by image hash so a
re-run only pays for new items.
"""
import base64
import hashlib
import json
import os
import re
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, 'data', 'vision.json')

TYPES = ['down', 'jacket', 'hoodie', 'sweater', 'shirt', 'tshirt', 'polo', 'suit',
         'dress', 'skirt', 'coat', 'shorts', 'jeans', 'pants', 'vest', 'windbreaker',
         'kids', 'other']

_config = None
_brand_names = None
_mem_cache = {}
_stats = {'requested': 0, 'cached': 0, 'calls': 0, 'failed': 0}
_lock = threading.Lock()
_auth_failed = False


def config(path=None):
    global _config
    if _config is None or path:
        with open(path or CONFIG_PATH, encoding='utf-8') as f:
            _config = json.load(f)
    return _config


def enabled():
    return bool(config().get('enabled', True)) and bool(os.environ.get('ZHIPU_API_KEY'))


def brand_list():
    global _brand_names
    if _brand_names is None:
        from .brands import load_registry
        reg = load_registry()
        _brand_names = sorted(reg.brands)
    return _brand_names


SECTIONS = ['footwear', 'clothing', 'bags', 'watches', 'belts', 'accessories']


def _prompt():
    return ('你是奢侈品商品分类器。看图片（必要时结合标题），只从给定清单选择。\n'
            '输出 JSON：{"section": "...", "type": "...", "brand": "...", '
            '"confidence": 0.0, "evidence": "..."}\n'
            f'section 只能是：{", ".join(SECTIONS)}。\n'
            f'type 是服装类型，只能是：{", ".join(TYPES)}；非服装或分不清选 other。\n'
            f'brand 只能从以下清单选择：{", ".join(brand_list())}；不确定或不在清单选 other。\n'
            'confidence 是 0–1 之间的小数，表示 section/type 判断的把握。\n'
            '标题（可能为空，仅作辅助）：')


def _norm_url(url):
    return re.sub(r'!320x320r|!\d+x\d+r', '!1080x1080r', url or '')


def _hashes(image_url):
    ver = config().get('promptVersion', 'v1')
    out = []
    for u in (image_url, _norm_url(image_url)):
        h = hashlib.sha1((u + '|' + ver).encode()).hexdigest()
        if h not in out:
            out.append(h)
    return out


def _cache_key(image_url):
    h = _hashes(image_url)[-1]
    return h, f"{config().get('cachePrefix', 'vision/v1')}/{h[:2]}/{h}.json.gz"


def _cache_get(image_url):
    from . import r2
    cache_prefix = config().get('cachePrefix', 'vision/v1')
    for h in _hashes(image_url):
        if h in _mem_cache:
            return _mem_cache[h]
        key = f'{cache_prefix}/{h[:2]}/{h}.json.gz'
        try:
            if r2.r2_enabled() and r2.exists(key):
                val = r2.get_json_gz(key)
                _mem_cache[h] = val
                return val
        except Exception:  # noqa: BLE001
            pass
    return None


def _cache_put(image_url, val):
    h, key = _cache_key(image_url)
    _mem_cache[h] = val
    try:
        from . import r2
        if r2.r2_enabled():
            r2.put_json_gz(key, val)
    except Exception:  # noqa: BLE001
        pass


def _post(model, image_url, title, session, base64_fallback=False):
    import requests
    url = f"{config().get('baseUrl', 'https://open.bigmodel.cn/api/paas/v4')}/chat/completions"
    img = image_url
    if base64_fallback:
        r = session.get(image_url, timeout=30)
        r.raise_for_status()
        img = 'data:image/jpeg;base64,' + base64.b64encode(r.content).decode()
    body = {
        'model': model,
        'messages': [{
            'role': 'user',
            'content': [
                {'type': 'text', 'text': _prompt() + (title or '')[:200]},
                {'type': 'image_url', 'image_url': {'url': img}},
            ],
        }],
        'temperature': 0,
        'response_format': {'type': 'json_object'},
    }
    r = session.post(url, json=body, timeout=60,
                     headers={'Authorization': f"Bearer {os.environ['ZHIPU_API_KEY']}"})
    if r.status_code in (400,) and not base64_fallback:
        return _post(model, image_url, title, session, base64_fallback=True)
    if r.status_code in (401, 403):
        raise PermissionError(f'HTTP {r.status_code}')
    if r.status_code in (429, 500, 502, 503, 504):
        wait = r.headers.get('Retry-After') or ''
        raise RuntimeError(f'HTTP {r.status_code} retry={wait}')
    r.raise_for_status()
    j = r.json()
    if str(j.get('error', {}).get('code', '')) in ('1305', '1302'):
        raise RuntimeError('errcode ' + str(j['error']['code']))
    content = j['choices'][0]['message']['content']
    if isinstance(content, list):
        content = ''.join(c.get('text', '') for c in content)
    m = re.search(r'\{.*\}', content or '', re.S)
    if not m:
        raise ValueError('no json in response')
    out = json.loads(m.group(0))
    typ = str(out.get('type') or '').strip().lower()
    if typ not in TYPES:
        typ = 'other'
    sec = str(out.get('section') or '').strip().lower()
    if sec not in SECTIONS:
        for pat, name in (('shoe|footwear', 'footwear'), ('bag', 'bags'),
                          ('watch', 'watches'), ('belt', 'belts'),
                          ('accessor', 'accessories'),
                          ('cloth|apparel|garment|wear', 'clothing')):
            if re.search(pat, sec):
                sec = name
                break
        else:
            sec = ''
    try:
        conf = float(out.get('confidence') or 0)
    except (TypeError, ValueError):
        conf = 0.0
    return {'section': sec, 'type': typ, 'brand': str(out.get('brand') or '').strip(),
            'image': image_url,
            'confidence': max(0.0, min(1.0, conf)),
            'evidence': str(out.get('evidence') or '')[:200]}


def classify(image_url, title='', session=None):
    """Type + brand for one item; None when vision is unavailable."""
    global _auth_failed
    if not image_url or not enabled() or _auth_failed:
        return None
    cached = _cache_get(image_url)
    if cached is not None:
        with _lock:
            _stats['cached'] += 1
        return cached
    import requests
    session = session or requests.Session()
    models = [config().get('model', 'glm-4.6v-flash')] + list(config().get('fallbacks') or [])
    for mi, model in enumerate(models):
        for attempt in range(3):
            try:
                val = _post(model, image_url, title, session)
                with _lock:
                    _stats['calls'] += 1
                _cache_put(image_url, val)
                return val
            except PermissionError as e:
                _auth_failed = True
                with _lock:
                    _stats['failed'] += 1
                    _stats['calls'] += 1
                print(f'  vision auth failed ({e}); disabling for this run', flush=True)
                return None
            except Exception as e:  # noqa: BLE001
                delay = 2 ** attempt
                m = re.search(r'retry=(\d+)', str(e))
                if m:
                    delay = min(30, max(delay, int(m.group(1))))
                if attempt == 2:
                    if mi == len(models) - 1:
                        with _lock:
                            _stats['failed'] += 1
                            _stats['calls'] += 1
                        print(f'  vision fail {image_url[-40:]}: {e}', flush=True)
                        return None
                time.sleep(delay)


def prefetch(image_urls, workers=16):
    """Bulk-load cached judgments: one listing plus parallel gets."""
    from concurrent.futures import ThreadPoolExecutor
    from . import r2
    if not r2.r2_enabled() or not image_urls:
        return {}
    prefix = config().get('cachePrefix', 'vision/v1') + '/'
    keys = {k for k, _ in r2.list_prefix(prefix)}
    pairs = []
    for url in image_urls:
        for h in _hashes(url):
            key = f'{prefix}{h[:2]}/{h}.json.gz'
            if key in keys:
                pairs.append((url, key))
                break
    out = {}

    def get(pair):
        url, key = pair
        try:
            return url, r2.get_json_gz(key)
        except Exception:  # noqa: BLE001
            return url, None

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for url, val in ex.map(get, pairs):
            if val:
                out[url] = val
    return out


def cached(image_url):
    """Cached result only (no network)."""
    if not image_url:
        return None
    return _cache_get(image_url)


def classify_many(items, workers=None, limit=None):
    """items: iterable of (key, image_url, title). Returns {key: result|None}."""
    from concurrent.futures import ThreadPoolExecutor
    cfg = config()
    workers = workers or int(cfg.get('concurrency') or 5)
    out = {}
    budget = limit if limit is not None else int(cfg.get('maxPerShard') or 1500)

    counter = {'n': 0}

    started = time.time()
    deadline = float(cfg.get('deadlineSeconds') or 0)

    def work(entry):
        key, image_url, title = entry
        with _lock:
            counter['n'] += 1
            n = counter['n']
        time.sleep((n % max(1, workers)) * 0.15)  # smooth the burst
        if _stats['calls'] >= budget:
            return key, None
        if deadline and time.time() - started > deadline:
            return key, None
        return key, classify(image_url, title)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for key, val in ex.map(work, list(items)):
            out[key] = val

    with _lock:
        _stats['requested'] += len(out)
    return out


def stats():
    return dict(_stats)

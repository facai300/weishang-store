"""Batch title translation with GLM text models, cached in R2.

One index per language (hash -> translation) keeps publishing fast: the
finalize step reads 9 small files instead of hundreds of thousands of
objects.
"""
import hashlib
import json
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LANGS = {
    'en': 'English', 'ja': 'Japanese', 'ko': 'Korean', 'es': 'Spanish',
    'fr': 'French', 'de': 'German', 'ru': 'Russian', 'ar': 'Arabic',
}
ZHIPU_MODELS = ['glm-4-flash', 'glm-4.5-flash', 'glm-4-air']
XAI_MODELS = ['grok-4.20-0309-non-reasoning', 'grok-4.3', 'grok-4.5']
ZHIPU_BASE = 'https://open.bigmodel.cn/api/paas/v4'
XAI_BASE = os.environ.get('XAI_BASE', 'https://api.x.ai/v1')


def provider():
    if os.environ.get('XAI_API_KEY'):
        return 'xai'
    if os.environ.get('ZHIPU_API_KEY'):
        return 'zhipu'
    return ''


def enabled():
    return bool(provider())


def title_hash(title):
    return hashlib.sha1(((title or '').strip() + '|v1').encode()).hexdigest()


import re as _re

_SCRIPTS = {
    'ja': _re.compile(r'[\u3040-\u30ff]'),
    'ko': _re.compile(r'[\uac00-\ud7af]'),
    'ru': _re.compile(r'[\u0400-\u04ff]'),
    'ar': _re.compile(r'[\u0600-\u06ff]'),
}
_CJK = _re.compile(r'[\u4e00-\u9fff]')
_blocked = False


def blocked():
    return _blocked


def valid(lang, value):
    v = (value or '').strip()
    if not v:
        return False
    if lang in ('ja', 'ko', 'ru', 'ar'):
        return bool(_SCRIPTS[lang].search(v))
    return not _CJK.search(v) and not _SCRIPTS['ru'].search(v) and not _SCRIPTS['ar'].search(v)


def index_key(lang):
    return f'translate/v1/{lang}/index.json.gz'


def load_index(lang):
    from . import r2
    try:
        if r2.r2_enabled() and r2.exists(index_key(lang)):
            return r2.get_json_gz(index_key(lang)) or {}
    except Exception:  # noqa: BLE001
        pass
    return {}


def save_index(lang, index):
    from . import r2
    r2.put_json_gz(index_key(lang), index)


def _post(model, lang, batch, session):
    prov = provider()
    base = XAI_BASE if prov == 'xai' else ZHIPU_BASE
    key = os.environ['XAI_API_KEY'] if prov == 'xai' else os.environ['ZHIPU_API_KEY']
    body = {
        'model': model,
        'messages': [{
            'role': 'user',
            'content': (
                f'Translate each product title into {LANGS[lang]}. Every output string must be '
                f'written only in {LANGS[lang]}; do not leave Chinese characters. Keep brand '
                'names, model numbers and sizes unchanged. Return JSON: {"t": ["...", "..."]} '
                f'with exactly {len(batch)} strings in the same order.\n'
                + json.dumps(batch, ensure_ascii=False)
            ),
        }],
        'temperature': 0,
        'response_format': {'type': 'json_object'},
    }
    r = session.post(f'{base}/chat/completions', json=body, timeout=90,
                     headers={'Authorization': f'Bearer {key}'})
    if r.status_code in (401, 403, 402):
        raise PermissionError(f'HTTP {r.status_code}')
    if r.status_code in (429, 500, 502, 503, 504):
        wait = r.headers.get('Retry-After') or ''
        raise RuntimeError(f'HTTP {r.status_code} retry={wait}')
    r.raise_for_status()
    j = r.json()
    content = j['choices'][0]['message']['content']
    if isinstance(content, list):
        content = ''.join(c.get('text', '') for c in content)
    m = re.search(r'\{.*\}', content or '', re.S)
    if not m:
        raise ValueError('no json')
    raw = m.group(0).replace(',]', ']').replace(',}', '}')
    try:
        out = json.loads(raw).get('t') or []
    except json.JSONDecodeError:
        arr = re.search(r'\[.*\]', raw, re.S)
        out = json.loads(arr.group(0)) if arr else []
    if len(out) != len(batch):
        raise ValueError(f'length {len(out)} != {len(batch)}')
    return [str(x) for x in out]


def translate_batch(lang, batch, session):
    import requests
    global _blocked
    if _blocked:
        return None
    session = session or requests.Session()
    models = XAI_MODELS if provider() == 'xai' else ZHIPU_MODELS
    for model in models:
        for attempt in range(2):
            try:
                return _post(model, lang, batch, session)
            except PermissionError:
                _blocked = True
                raise
            except Exception as e:  # noqa: BLE001
                delay = 2 ** attempt
                m = re.search(r'retry=(\d+)', str(e))
                if m:
                    delay = min(20, max(delay, int(m.group(1))))
                if attempt == 1 and model == models[-1]:
                    print(f'  translate fail: {e}', flush=True)
                    return None
                time.sleep(delay)
    return None

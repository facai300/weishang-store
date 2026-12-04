import io, json, os, re, urllib.request
from datetime import datetime, timezone
from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, 'public')
CAT = os.path.join(OUT, 'catalog')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36'
_session = None


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'other'


def hd(url):
    if not isinstance(url, str):
        return ''
    return re.sub(r'!320x320r', '!1080x1080r', url)


def fetch_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def fetch_image(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': 'https://www.szwego.com/'})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read()


def get_session():
    global _session
    if _session is None:
        from rembg import new_session
        _session = new_session('u2net')
    return _session


def cutout(url, dst, max_side=480):
    from rembg import remove
    img = Image.open(io.BytesIO(fetch_image(url)))
    img = ImageOps.exif_transpose(img).convert('RGB')
    if max(img.size) > 1800:
        img.thumbnail((1800, 1800), Image.LANCZOS)
    out = remove(img, session=get_session(), post_process_mask=True)
    if out.mode != 'RGBA':
        out = out.convert('RGBA')
    bbox = out.getchannel('A').getbbox()
    if not bbox:
        raise RuntimeError('empty alpha')
    out = out.crop(bbox)
    w, h = out.size
    pad = int(max(w, h) * 0.06)
    canvas = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    canvas.paste(out, (pad, pad), out)
    canvas.thumbnail((max_side, max_side), Image.LANCZOS)
    canvas.save(dst, 'WEBP', quality=88, method=6)


def upload_r2(path, key):
    import boto3
    s3 = boto3.client(
        's3', endpoint_url=os.environ['R2_ENDPOINT'],
        aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'],
        aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'],
        region_name='auto',
    )
    s3.upload_file(path, os.environ['R2_BUCKET'], key, ExtraArgs={
        'ContentType': 'image/webp',
        'CacheControl': 'public,max-age=31536000,immutable',
    })


def cover_key(source_id, item_id, legacy=False):
    return f'covers/{item_id}.webp' if legacy else f'covers/{source_id}/{item_id}.webp'


def cover_url(public_base, source_id, item_id, legacy=False):
    base = (public_base or '').rstrip('/')
    return f'{base}/{cover_key(source_id, item_id, legacy)}' if base else ''


def write_chunks(out_dir, prefix, leaf_id, items, chunk=50):
    chunks = []
    for n in range(0, len(items), chunk):
        fname = f'{leaf_id}-{n // chunk:03d}.json'
        json.dump({'items': items[n:n + chunk]}, open(os.path.join(out_dir, fname), 'w'), ensure_ascii=False)
        chunks.append(f'{prefix}/leaves/{fname}')
    return chunks


def now_iso():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')

"""Tiny R2 (S3) helper shared by the unattended pipeline."""
import gzip
import io
import json
import os

_client = None


def client():
    global _client
    if _client is None:
        import boto3
        from botocore.config import Config
        _client = boto3.client(
            's3',
            endpoint_url=os.environ['R2_ENDPOINT'],
            aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'],
            aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'],
            region_name='auto',
            config=Config(retries={'max_attempts': 3, 'mode': 'standard'}),
        )
    return _client


def bucket():
    return os.environ['R2_BUCKET']


def exists(key):
    from botocore.exceptions import ClientError
    try:
        client().head_object(Bucket=bucket(), Key=key)
        return True
    except ClientError as e:
        if e.response.get('Error', {}).get('Code') in ('404', 'NoSuchKey', 'NotFound'):
            return False
        raise


def delete(key):
    client().delete_object(Bucket=bucket(), Key=key)


def get_bytes(key):
    return client().get_object(Bucket=bucket(), Key=key)['Body'].read()


def put_bytes(key, data, content_type='application/octet-stream', cache=None, encoding=None):
    extra = {'ContentType': content_type}
    if cache:
        extra['CacheControl'] = cache
    if encoding:
        extra['ContentEncoding'] = encoding
    client().put_object(Bucket=bucket(), Key=key, Body=data, **extra)


def put_file(path, key, content_type='application/octet-stream', cache=None):
    extra = {'ContentType': content_type}
    if cache:
        extra['CacheControl'] = cache
    client().upload_file(path, bucket(), key, ExtraArgs=extra)


def put_json_gz(key, obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    put_bytes(key, gzip.compress(raw, 6), 'application/json', encoding='gzip')


def get_json_gz(key):
    return json.loads(gzip.decompress(get_bytes(key)).decode('utf-8'))


def list_prefix(prefix, page_size=1000):
    """Yield (key, size) for every object under prefix."""
    token = None
    while True:
        kw = {'Bucket': bucket(), 'Prefix': prefix, 'MaxKeys': page_size}
        if token:
            kw['ContinuationToken'] = token
        r = client().list_objects_v2(**kw)
        for obj in r.get('Contents') or []:
            yield obj['Key'], obj['Size']
        if not r.get('IsTruncated'):
            break
        token = r.get('NextContinuationToken')


def prefix_bytes(prefix):
    return sum(size for _, size in list_prefix(prefix))


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def r2_enabled():
    return bool(os.environ.get('R2_ENDPOINT') and os.environ.get('R2_ACCESS_KEY_ID'))

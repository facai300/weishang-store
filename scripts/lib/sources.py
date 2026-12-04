import json, os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCES_PATH = os.path.join(ROOT, 'data', 'sources.json')
PROXY = 'https://weishang-store.pages.dev/szw2-x7k2m9'


def load_sources():
    return json.load(open(SOURCES_PATH))['sources']


def get_source(source_id):
    for s in load_sources():
        if s['id'] == source_id:
            return s
    raise KeyError(source_id)


def enabled_sources():
    return [s for s in load_sources() if s.get('enabled', True)]

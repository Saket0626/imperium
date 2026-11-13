"""Release-pinned public Canvas institution choices.

Only publisher-provided public configuration enters this catalog. It performs
no lookup or provider operation and does not persist a selected institution.
"""
from dataclasses import dataclass
import hashlib
import json
import re
import unicodedata
from urllib.parse import urlsplit

from .canvas_connection_setup import CanvasPublicClient


MAX_INSTITUTIONS = 32
MAX_CATALOG_BYTES = 32768
CATALOG_FILENAME = 'canvas-institution-catalog.json'
_ID = re.compile(r'[a-z][a-z0-9-]{0,39}')


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate institution catalog field')
        result[key] = value
    return result


def _display(value, limit):
    if (type(value) is not str or not value or not value.isprintable()
            or value != ' '.join(value.split())
            or unicodedata.normalize('NFC', value) != value
            or len(value.encode('utf-8')) > limit):
        raise ValueError('institution catalog text')
    return value


@dataclass(frozen=True)
class Institution:
    key: str
    label: str
    client: CanvasPublicClient


class InstitutionCatalog:
    """Validated fixed choices. Search never determines which choice to use."""

    @classmethod
    def from_pinned_bytes(cls, raw, sha256):
        if (type(sha256) is not str or not re.fullmatch('[a-f0-9]{64}', sha256)
                or type(raw) is not bytes or hashlib.sha256(raw).hexdigest() != sha256):
            raise ValueError('institution catalog pin')
        return cls.from_publisher_bytes(raw)

    @classmethod
    def from_publisher_bytes(cls, raw):
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_CATALOG_BYTES:
            raise ValueError('institution catalog size')
        return cls(json.loads(raw.decode('utf-8'), object_pairs_hook=_unique))

    def __init__(self, record):
        if (type(record) is not dict or set(record) != {'profile', 'institutions'}
                or record['profile'] != 'canvas-institution-catalog-v1'
                or type(record['institutions']) is not list
                or not 1 <= len(record['institutions']) <= MAX_INSTITUTIONS):
            raise ValueError('institution catalog')
        entries = {}
        origins = set()
        for row in record['institutions']:
            if (type(row) is not dict or set(row) != {'key', 'label', 'publisher'}
                    or type(row['key']) is not str or not _ID.fullmatch(row['key']) or row['key'] in entries):
                raise ValueError('institution catalog entry')
            label = _display(row['label'], 96)
            publisher = row['publisher']
            if (type(publisher) is not dict or set(publisher) != {'origin', 'client_id', 'callback', 'scopes'}
                    or type(publisher['scopes']) is not list):
                raise ValueError('institution publisher')
            client = CanvasPublicClient(publisher['origin'], publisher['client_id'], publisher['callback'],
                                        tuple(publisher['scopes']))
            if client.origin in origins:
                raise ValueError('duplicate institution origin')
            origins.add(client.origin)
            entries[row['key']] = Institution(row['key'], label, client)
        self._entries = entries
        self._ordered = tuple(sorted(entries.values(), key=lambda entry: (entry.label.casefold(), entry.key)))
        if len(json.dumps(self.choices(), ensure_ascii=True)) > 6400:
            raise ValueError('institution catalog presentation size')

    def supports_scope(self, scope, *, institution_key=None):
        return self.supports_scopes((scope,), institution_key=institution_key)

    def supports_scopes(self, scopes, *, institution_key=None):
        required = set(scopes)
        return any(required.issubset(entry.client.scopes) for entry in self._ordered
                   if institution_key is None or entry.key == institution_key)

    def required_callback_hosts(self, *, institution_key=None, scopes=()):
        """Hosts to compare against the signed app's associated-domain review."""
        required = set(scopes)
        return tuple(sorted({urlsplit(entry.client.callback).hostname for entry in self._ordered
                             if (institution_key is None or entry.key == institution_key)
                             and required.issubset(entry.client.scopes)}))

    def choices(self, query=''):
        if type(query) is not str or len(query) > 96:
            raise ValueError('institution search')
        query = ' '.join(query.split())
        if query:
            query = _display(unicodedata.normalize('NFC', query), 96).casefold()
        return [{'key': entry.key, 'label': entry.label, 'domain': entry.client.origin[len('https://'):]}
                for entry in self._ordered if query in entry.label.casefold()]

    def select(self, key, *, confirmed):
        if confirmed is not True or type(key) is not str or key not in self._entries:
            raise ValueError('institution selection unavailable')
        return self._entries[key]


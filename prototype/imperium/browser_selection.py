"""Validate supplied browser-selection claims and admit explicitly confirmed text.

No browser, path, account, inference, network or send access. The packet and
confirmation are caller assertions, not proof of a gesture or human identity.
The selected-text grant authorizes this supplied source only, not future reads.
"""
from dataclasses import dataclass
import hashlib
import json
import math
import threading
import time
import unicodedata
import uuid
from urllib.parse import urlsplit

from .broker import Rejected, database
from .selected_uploads import SelectedUploads, _identity

_ORIGIN = 'caller-supplied browser-selection claims; page and gesture unverified'
_FILENAME = 'browser-selection.txt'


class BrowserSelectionFault(ValueError):
    def __init__(self):
        super().__init__('browser-selection-refused')


def _refuse():
    raise BrowserSelectionFault()


def _utf8(value, cap, nonblank=True):
    if type(value) is not str or '\0' in value or (nonblank and not value.strip()):
        _refuse()
    try:
        raw = value.encode('utf-8')
    except UnicodeEncodeError:
        raise BrowserSelectionFault() from None
    if len(raw) > cap:
        _refuse()
    return raw


def _closed(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        _refuse()


@dataclass(frozen=True)
class BrowserSelection:
    content: bytes
    sha256: str
    packet: bytes
    packet_sha256: str

    def claims(self):
        # A fresh object; callers cannot change the validated record.
        return json.loads(self.packet)


def _source_claims(source):
    _closed(source, ('url', 'tab_id', 'document_id', 'received_at_ms'))
    try:
        source = {k: source[k] for k in ('url', 'tab_id', 'document_id', 'received_at_ms')}
    except (KeyError, RuntimeError):
        raise BrowserSelectionFault() from None
    _utf8(source['url'], 4096)
    _utf8(source['document_id'], 128)
    if any(c.isspace() or unicodedata.category(c) == 'Cc' for c in source['document_id']):
        _refuse()
    for key, cap in [('tab_id', 2147483647), ('received_at_ms', 9007199254740991)]:
        if type(source[key]) is not int or not 0 <= source[key] <= cap:
            _refuse()
    url = source['url']
    if (not url.startswith('https://') or any(ord(c) > 127 or c.isspace()
            or unicodedata.category(c) == 'Cc' for c in url)
            or '?' in url or '#' in url or '\\' in url):
        _refuse()
    try:
        parsed = urlsplit(url)
        valid = (parsed.scheme == 'https' and parsed.hostname and parsed.netloc
                 and parsed.username is None and parsed.password is None
                 and parsed.port != 443 and parsed.path.startswith('/'))
    except ValueError:
        raise BrowserSelectionFault() from None
    if not valid:
        _refuse()
    return source


def validate_browser_selection(value):
    """Accept the closed v1 packet, preserving exact text and supplied metadata."""
    _closed(value, ('version', 'kind', 'text', 'source', 'authority', 'page'))
    if (any(type(value[k]) is not str for k in ('kind', 'authority', 'page'))
            or type(value['version']) is not int or value['version'] != 1
            or value['kind'] != 'browser-selection'
            or value['authority'] != 'read-only-source' or value['page'] != 'unverified'):
        _refuse()
    text = value['text']
    content = _utf8(text, 8192)
    source = _source_claims(value['source'])
    # Rebuild from copied scalar fields; never retain caller dictionaries.
    packet = {'version': 1, 'kind': 'browser-selection', 'text': text,
              'source': {k: source[k] for k in ('url', 'tab_id', 'document_id', 'received_at_ms')},
              'authority': 'read-only-source', 'page': 'unverified'}
    encoded = json.dumps(packet, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(encoded) > 12000:
        _refuse()
    return BrowserSelection(content, hashlib.sha256(content).hexdigest(), encoded,
                            hashlib.sha256(encoded).hexdigest())


class BrowserSelectionStore:
    """Use existing selected-text receipt/revoke/read contracts, atomically."""
    def __init__(self, broker):
        self.broker = broker
        self.selected = SelectedUploads(broker)

    def admit(self, identity, packet, human_confirmed, acknowledged):
        identity = _identity(identity)
        if human_confirmed is not True or acknowledged is not True:
            _refuse()
        record = validate_browser_selection(packet)
        source_id, grant_id = 'selected:' + identity, 'upload:' + identity
        with self.broker.ownership(), database(self.broker.task_path) as db:
            self.broker._require_current(db)
            old = db.execute('SELECT * FROM selected_uploads WHERE id=?', (identity,)).fetchone()
            if old:
                acquired = db.execute('SELECT metadata FROM source_acquisitions WHERE source_id=?',
                                      (old['source_id'],)).fetchone()
                try:
                    metadata = json.loads(acquired['metadata']) if acquired else {}
                except (ValueError, TypeError):
                    raise BrowserSelectionFault() from None
                if (type(metadata) is not dict or old['filename'] != _FILENAME or old['sha256'] != record.sha256
                        or old['origin'] != _ORIGIN or metadata.get('profile') != 'browser-selection-v1'
                        or metadata.get('packet_sha256') != record.packet_sha256
                        or metadata.get('browser_claims') != record.claims()['source']
                        or metadata.get('page') != 'unverified'):
                    _refuse()
                return self.selected._receipt(db, old, True)
            if (db.execute('SELECT 1 FROM grants WHERE id=?', (grant_id,)).fetchone()
                    or db.execute('SELECT 1 FROM sources WHERE id=?', (source_id,)).fetchone()):
                _refuse()
            metadata = {'origin': _ORIGIN, 'basename': _FILENAME, 'bytes': len(record.content),
                        'sha256': record.sha256, 'human_selected': True, 'acknowledged': True,
                        'profile': 'browser-selection-v1', 'packet_sha256': record.packet_sha256,
                        'browser_claims': record.claims()['source'], 'page': 'unverified',
                        'scope': 'this confirmed supplied text only; no browser/account access or contact verification'}
            db.execute('INSERT INTO grants VALUES(?,1,1,?)', (grant_id, 'selected-text'))
            db.execute('INSERT INTO sources VALUES(?,?,?,?,?,1)',
                       (source_id, record.content, 'selected-text-v1', record.sha256, grant_id))
            db.execute('INSERT INTO source_acquisitions VALUES(?,?)', (source_id, json.dumps(metadata)))
            db.execute('INSERT INTO selected_uploads VALUES(?,?,?,?,?,?)',
                       (identity, _FILENAME, record.sha256, source_id, grant_id, _ORIGIN))
            row = db.execute('SELECT * FROM selected_uploads WHERE id=?', (identity,)).fetchone()
            return self.selected._receipt(db, row, False)


    def _saved_view(self, db, row, *, preview=False):
        grant = db.execute('SELECT active FROM grants WHERE id=?', (row['grant_id'],)).fetchone()
        if not grant or not grant['active']:
            return None
        receipt = self.selected._receipt(db,row)
        if not receipt['eligible']:
            return None
        try:
            acquisition = db.execute('SELECT metadata FROM source_acquisitions WHERE source_id=?',
                                     (row['source_id'],)).fetchone()
            metadata = json.loads(acquisition['metadata']) if acquisition else {}
            if (metadata['profile'] != 'browser-selection-v1' or metadata['page'] != 'unverified'
                    or metadata['human_selected'] is not True or metadata['acknowledged'] is not True
                    or metadata['sha256'] != row['sha256'] or row['filename'] != _FILENAME):
                _refuse()
            claims = _source_claims(metadata['browser_claims'])
            snapshot = self.broker._source_snapshot(db, row['source_id'])
            if (len(snapshot.content) > 8192 or type(metadata['bytes']) is not int
                    or metadata['bytes'] != len(snapshot.content)):
                _refuse()
            # The stored packet digest binds the original selected bytes to the
            # supplied claims. This detects inconsistent records, not whether a
            # real page or gesture matched what the browser claimed.
            text = snapshot.content.decode('utf-8')
            record = validate_browser_selection({'version': 1, 'kind': 'browser-selection',
                'text': text, 'source': claims, 'authority': 'read-only-source', 'page': 'unverified'})
            if record.packet_sha256 != metadata['packet_sha256'] or record.sha256 != row['sha256']:
                _refuse()
        except Rejected:
            return None
        except (KeyError, TypeError, ValueError):
            raise BrowserSelectionFault() from None
        view = {key:receipt[key] for key in ('id','source_id','sha256','kind','eligible')} | {'url':claims['url']}
        return (view, text) if preview else view

    def inspect(self):
        """List recent explicitly saved browser sources without returning their text."""
        with self.broker.ownership(), database(self.broker.task_path) as db:
            rows = db.execute("SELECT * FROM selected_uploads WHERE origin=? ORDER BY rowid DESC LIMIT 26",
                              (_ORIGIN,)).fetchall()
            items = []
            omitted = excluded = 0
            for row in rows[:25]:
                try:
                    view = self._saved_view(db,row)
                except BrowserSelectionFault:
                    omitted += 1
                    continue
                if view is None:
                    excluded += 1
                else:
                    items.append(view)
            return {'status':'saved-browser-sources-v1','items':items,
                    'truncated':len(rows)>25,'omitted':omitted,'excluded':excluded}

    def current(self, identity, expected_sha256, *, preview=False):
        identity = _identity(identity)
        if type(expected_sha256) is not str or len(expected_sha256) != 64 or any(
                character not in '0123456789abcdef' for character in expected_sha256):
            _refuse()
        with self.broker.ownership(), database(self.broker.task_path) as db:
            row = db.execute('SELECT * FROM selected_uploads WHERE id=? AND origin=?',
                             (identity,_ORIGIN)).fetchone()
            if not row or row['sha256'] != expected_sha256:
                _refuse()
            current = self._saved_view(db,row,preview=preview)
            if current is None:
                _refuse()
            if not preview:
                return {'status':'saved-browser-source-current-v1','item':current}
            view, text = current
            return {'status':'saved-browser-source-preview-v1','item':view,'text':text}


class BrowserSelectionSession:
    """Volatile host preview, a separate confirmed text-store admission step.

    The 60-second host clock is independent of the caller's received_at_ms.
    No HTTP/native endpoint is installed or wired by constructing this object.
    """
    def __init__(self, broker, clock=time.monotonic, admission_guard=None):
        if admission_guard is not None and not callable(admission_guard):
            _refuse()
        self.store = BrowserSelectionStore(broker)
        self._admission_guard = admission_guard
        self._clock = clock
        self._lock = threading.RLock()
        self._generation = 0
        self._closed = False
        self._pending = None
        self._last_time = None

    def _now(self):
        try:
            value = self._clock()
        except Exception:
            raise BrowserSelectionFault() from None
        if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
                or (self._last_time is not None and value < self._last_time)):
            _refuse()
        self._last_time = value
        return value

    def prepare(self, packet):
        record = validate_browser_selection(packet)
        with self._lock:
            if self._closed:
                _refuse()
            self._generation += 1
            generation = self._generation
            self._pending = None
            now = self._now()
            if self._closed or self._generation != generation:
                _refuse()
            identity = str(uuid.uuid4())
            self._pending = (identity, record, now + 60)
            return {'status': 'browser-selection-preview', 'id': identity,
                    'packet': record.claims(), 'authority': 'preview-only',
                    'expires_in_seconds': 60, 'confirmation': 'exact supplied text and unverified source claims'}

    def _current_preview(self):
        if self._closed or self._pending is None:
            return None
        pending, generation = self._pending, self._generation
        try:
            now = self._now()
            if (self._closed or generation != self._generation or self._pending is not pending
                    or now >= pending[2]):
                if generation == self._generation:
                    self._pending = None
                return None
        except Exception:
            if generation == self._generation:
                self._pending = None
            raise
        return pending, now

    def pending_identity(self):
        """Check expiry without constructing a text or source projection."""
        with self._lock:
            current = self._current_preview()
            return current[0][0] if current else None

    def pending(self):
        with self._lock:
            current = self._current_preview()
            if current is None:
                return None
            pending, now = current
            return {'status':'browser-selection-preview','id':pending[0],
                    'packet':pending[1].claims(),'authority':'preview-only',
                    'expires_in_seconds':max(0, pending[2]-now),
                    'confirmation':'exact supplied text and unverified source claims'}

    def confirm(self, identity, human_confirmed, acknowledged):
        with self._lock:
            if self._closed or self._pending is None or self._pending[0] != identity:
                _refuse()
            pending, generation = self._pending, self._generation
            try:
                now = self._now()
                if (self._closed or generation != self._generation or self._pending is not pending
                        or now >= pending[2] or human_confirmed is not True or acknowledged is not True):
                    _refuse()
                if self._admission_guard is not None:
                    def permitted():
                        try:
                            return self._admission_guard() is True
                        except Exception:
                            return False

                    # Either clock can finish while the other approval changes.
                    if (not permitted() or self._now() >= pending[2] or not permitted() or self._closed
                            or generation != self._generation or self._pending is not pending):
                        _refuse()
                result = self.store.admit(identity, pending[1].claims(), human_confirmed, acknowledged)
            except Exception:
                if generation == self._generation:
                    self._pending = None
                raise
            self._pending = None
            return result

    def cancel(self, close=False):
        with self._lock:
            self._generation += 1
            self._closed = self._closed or close
            self._pending = None

    def close(self):
        self.cancel(close=True)

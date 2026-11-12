"""Navigation-only extension protocol. Injected transport, no install or I/O.

The host accepts explicit homepage requests; extension acknowledgements remain
claims, never independent page observations. Reconnection/cancellation invalidates
undispatched work. A taken command is never retried, including after disconnect.
"""
import copy
import json
import re
import struct
import threading
import time
import uuid

from .browser_navigation import URL, explicit_request
from .runtime import RuntimeFault

MAX_FRAME = 16384
MAX_DEPTH = 8
DISPATCH_SECONDS = 5


def _bounded_depth(value):
    # Independent of CPython parser recursion limits; never recursively walk it.
    pending = [(value, 1)]
    while pending:
        node, depth = pending.pop()
        if type(node) in (dict, list):
            if depth > MAX_DEPTH:
                raise ValueError('depth')
            children = node.values() if type(node) is dict else node
            pending.extend((child, depth + 1) for child in children)


def encode_frame(message):
    if type(message) is not dict:
        raise RuntimeFault('bridge-frame-object')
    try:
        _bounded_depth(message)
        body = json.dumps(message, ensure_ascii=False, allow_nan=False,
                          separators=(',', ':')).encode('utf-8')
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise RuntimeFault('bridge-frame') from None
    if not body or len(body) > MAX_FRAME:
        raise RuntimeFault('bridge-frame-bound')
    return struct.pack('=I', len(body)) + body


def _exact(stream, size):
    result = bytearray()
    while len(result) < size:
        block = stream.read(size - len(result))
        if not block:
            raise RuntimeFault('bridge-frame-truncated')
        result.extend(block)
    return bytes(result)


def read_frame(stream):
    first = stream.read(1)
    if first == b'':
        return None
    header = first + _exact(stream, 3)
    size = struct.unpack('=I', header)[0]
    if size == 0 or size > MAX_FRAME:
        raise RuntimeFault('bridge-frame-bound')
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError('duplicate')
            result[key] = value
        return result
    def constant(_):
        raise ValueError('constant')
    try:
        message = json.loads(_exact(stream, size).decode('utf-8'),
                             object_pairs_hook=pairs, parse_constant=constant)
        _bounded_depth(message)
        json.dumps(message, ensure_ascii=False, allow_nan=False).encode('utf-8')
    except (ValueError, UnicodeError, RecursionError):
        raise RuntimeFault('bridge-frame-json') from None
    if type(message) is not dict:
        raise RuntimeFault('bridge-frame-object')
    return message


class BrowserBridge:
    def __init__(self, extension_id, clock=None):
        if type(extension_id) is not str or re.fullmatch('[a-p]{32}', extension_id) is None:
            raise RuntimeFault('bridge-extension-id')
        self.origin = 'chrome-extension://' + extension_id + '/'
        self._clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._session = None
        self._expires = 0
        self._closed = False
        self._operations = {}
        self._dispatch_until = {}

    def _expire_queued(self):
        now = self._clock()
        for identity, operation in self._operations.items():
            if operation['status'] == 'queued' and now >= self._dispatch_until[identity]:
                operation['status'] = 'not-sent'

    def _invalidate(self):
        for op in self._operations.values():
            if op['status'] == 'queued':
                op['status'] = 'not-sent'
            elif op['status'] == 'dispatched':
                op['status'] = 'outcome-unknown'
        self._session = None

    def connect(self, origin):
        with self._lock:
            if self._closed or type(origin) is not str or origin != self.origin:
                raise RuntimeFault('bridge-origin')
            self._invalidate()
            self._session = str(uuid.uuid4())
            self._expires = self._clock() + 300
            return {'version':1, 'session':self._session, 'capabilities':['navigate.doordash-home'],
                    'reads':False, 'screen':False, 'accounts':False}

    def _current(self, session):
        if self._closed or self._session is None or type(session) is not str or session != self._session:
            raise RuntimeFault('bridge-session')
        if self._clock() >= self._expires:
            self._invalidate()
            raise RuntimeFault('bridge-expired')

    def prepare(self, text):
        if not explicit_request(text):
            raise RuntimeFault('bridge-explicit-request')
        with self._lock:
            self._current(self._session)
            if len(self._operations) >= 64:
                raise RuntimeFault('bridge-session-limit')
            identity = str(uuid.uuid4())
            op = {'id':identity, 'status':'queued', 'command':'navigate.doordash-home',
                  'url':URL, 'page':'not-observed', 'authority':'public-navigation-only',
                  'tab_id':None}
            self._operations[identity] = op
            self._dispatch_until[identity] = self._clock() + DISPATCH_SECONDS
            return copy.deepcopy(op)

    def exchange(self, session, message):
        with self._lock:
            self._current(session)
            self._expire_queued()
            if type(message) is not dict:
                raise RuntimeFault('bridge-message')
            if message == {'type':'poll'}:
                for op in self._operations.values():
                    if op['status'] == 'queued':
                        op['status'] = 'dispatched'
                        return {'type':'navigate', 'id':op['id'], 'url':op['url']}
                return {'type':'idle'}
            if set(message) != {'type', 'id', 'status', 'tab_id'} or message['type'] != 'result':
                raise RuntimeFault('bridge-message')
            identity, status, tab = message['id'], message['status'], message['tab_id']
            if type(identity) is not str or identity not in self._operations or status not in ('opened', 'failed'):
                raise RuntimeFault('bridge-result')
            if (status == 'opened' and (type(tab) is not int or not 0 <= tab <= 2147483647)) or (status == 'failed' and tab is not None):
                raise RuntimeFault('bridge-result')
            op = self._operations[identity]
            # First acknowledgement wins. Queued/canceled work cannot be revived.
            if op['status'] == 'dispatched':
                op['status'] = 'extension-reported-' + status
                op['tab_id'] = tab
            return copy.deepcopy(op)

    def status(self, identity):
        with self._lock:
            self._expire_queued()
            if self._session is not None and self._clock() >= self._expires:
                self._invalidate()
            if type(identity) is not str or identity not in self._operations:
                raise RuntimeFault('bridge-operation')
            return copy.deepcopy(self._operations[identity])

    def cancel_operation(self, identity):
        with self._lock:
            self._expire_queued()
            if type(identity) is not str or identity not in self._operations:
                raise RuntimeFault('bridge-operation')
            op = self._operations[identity]
            if op['status'] == 'queued':
                op['status'] = 'not-sent'
            elif op['status'] == 'dispatched':
                op['status'] = 'outcome-unknown'

    def disconnect(self, session):
        # Transport cleanup may arrive after a newer connection has taken over.
        # An old/uninitialized connection cannot cancel the new lease.
        with self._lock:
            if type(session) is str and session == self._session:
                self._invalidate()

    def cancel(self, close=False):
        with self._lock:
            self._invalidate()
            self._closed = self._closed or close

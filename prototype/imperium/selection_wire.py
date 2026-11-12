"""Opt-in source-only native profile; no Chrome, read grant or send capability.

The origin is asserted by the already-paired native runner. This is not OS
identity or same-user containment. Accepted previews outlive a normal peer EOF
for host UI review, bounded by the inbox's independent grant and 60s deadline.
"""
import re
import threading
import time
import uuid
from .browser_selection import BrowserSelectionFault, validate_browser_selection
from .runtime import RuntimeFault


def _identity(value):
    try:
        if type(value) is not str or str(uuid.UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise RuntimeFault('selection-wire-id') from None
    return value


class SelectionReceiver:
    def __init__(self, extension_origin, inbox, clock=time.monotonic):
        if (type(extension_origin) is not str
                or not re.fullmatch(r'chrome-extension://[a-p]{32}/', extension_origin)
                or not callable(clock)):
            raise RuntimeFault('selection-wire-configuration')
        self._origin, self._inbox, self._clock = extension_origin, inbox, clock
        self._lock = threading.RLock()
        self._sessions, self._seen = {}, set()
        self._closed = False
        self._last_now = None

    def _now(self):
        try:
            value = self._clock()
        except Exception:
            raise RuntimeFault('selection-wire-clock') from None
        if (type(value) not in (int, float) or not 0 <= value < 1e15
                or (self._last_now is not None and value < self._last_now)):
            raise RuntimeFault('selection-wire-clock')
        self._last_now = value
        return value

    def _permission(self):
        result = self._inbox.permission()
        if type(result) is not dict or result.get('available') is not True:
            raise RuntimeFault('selection-wire-unavailable')
        return result['origin']

    def connect(self, origin):
        with self._lock:
            if self._closed or origin != self._origin:
                raise RuntimeFault('selection-wire-origin')
            now = self._now()
            self._sessions = {k:v for k,v in self._sessions.items() if now < v}
            if len(self._sessions) >= 2:
                raise RuntimeFault('selection-wire-limit')
            source_origin = self._permission()
            if self._closed:
                raise RuntimeFault('selection-wire-closed')
            session = str(uuid.uuid4())
            self._sessions[session] = now + 300
            return {'type':'selection-hello','version':1,'session':session,
                    'source_origin':source_origin,'lifetime_seconds':300,'authority':'preview-only'}

    def disconnect(self, session):
        with self._lock:
            self._sessions.pop(session, None)

    def offer(self, session, identity, packet):
        identity = _identity(identity)
        # Validate and copy before any intake callback; source data never becomes
        # an operation name, grant, native configuration or navigation URL.
        record = validate_browser_selection(packet)
        with self._lock:
            self._check(session)
            if identity in self._seen or len(self._seen) >= 64:
                raise RuntimeFault('selection-wire-replay-or-limit')
            self._seen.add(identity)  # Consume before callback: no retry/replay.
            offered = self._inbox.offer(record.claims())
            preview_id = None
            try:
                if type(offered) is not dict or set(offered) != {'status','id','authority'}:
                    raise RuntimeFault('selection-wire-intake')
                preview_id = _identity(offered['id'])
                if offered['status'] != 'browser-selection-offered' or offered['authority'] != 'preview-only':
                    raise RuntimeFault('selection-wire-intake')
                self._check(session)
            except Exception:
                if preview_id is not None:
                    self._inbox.cancel(identity=preview_id)
                raise
            return {'type':'selection-receipt','session':session,'id':identity,
                    'status':'preview-pending','preview_id':preview_id,'authority':'preview-only'}

    def _check(self, session):
        if self._closed or type(session) is not str or session not in self._sessions:
            raise RuntimeFault('selection-wire-session')
        deadline = self._sessions[session]
        now = self._now()
        if self._closed or self._sessions.get(session) != deadline or now >= deadline:
            raise RuntimeFault('selection-wire-session')
        self._permission()
        if self._closed or self._sessions.get(session) != deadline:
            raise RuntimeFault('selection-wire-session')

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._sessions.clear()
            self._inbox.cancel()


class SelectionConnection:
    def __init__(self, receiver, origin):
        self._receiver, self._origin = receiver, origin
        self._session, self._closed = None, False
        self._lock = threading.RLock()

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                self._receiver.disconnect(self._session)

    def handle(self, message):
        with self._lock:
            try:
                return self._handle(message)
            except BaseException:
                self.close()
                raise

    def _handle(self, message):
        if self._closed or type(message) is not dict:
            raise RuntimeFault('selection-wire-message')
        if self._session is None:
            if (set(message) != {'type','version'} or message['type'] != 'selection-hello'
                    or type(message['version']) is not int or message['version'] != 1):
                raise RuntimeFault('selection-wire-hello')
            result = self._receiver.connect(self._origin)
            if self._closed:
                self._receiver.disconnect(result['session'])
                raise RuntimeFault('selection-wire-closed')
            self._session = result['session']
            return result
        if (set(message) != {'type','session','id','packet'} or message['type'] != 'selection'
                or message['session'] != self._session):
            raise RuntimeFault('selection-wire-message')
        return self._receiver.offer(self._session, message['id'], message['packet'])

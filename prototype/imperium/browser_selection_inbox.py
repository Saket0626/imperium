"""In-process bounded intake for a future granted browser adapter.

No native reader is connected here. HTTP exposes only pending-preview controls,
never a packet-upload method. The injected grant callback does not issue grants.
"""
import threading
from urllib.parse import urlsplit
from .browser_selection import BrowserSelectionSession, BrowserSelectionFault, validate_browser_selection


class BrowserSelectionInbox:
    def __init__(self, broker, origin, has_grant, clock=None, admission_guard=None):
        if type(origin) is not str or not callable(has_grant):
            raise BrowserSelectionFault()
        try:
            sample = validate_browser_selection({'version':1,'kind':'browser-selection','text':'origin check',
                'source':{'url':origin+'/', 'tab_id':0,'document_id':'origin','received_at_ms':0},
                'authority':'read-only-source','page':'unverified'})
            parsed = urlsplit(sample.claims()['source']['url'])
            if origin != 'https://' + parsed.netloc or parsed.path != '/':
                raise BrowserSelectionFault()
        except Exception:
            raise BrowserSelectionFault() from None
        self._origin, self._has_grant = origin, has_grant
        self._session = BrowserSelectionSession(broker, admission_guard=admission_guard,
            **({'clock':clock} if clock is not None else {}))
        self._lock = threading.RLock()
        self._generation, self._closed, self._checking = 0, False, False

    def _allowed(self, generation):
        if self._closed or generation != self._generation or self._checking:
            return False
        try:
            self._checking = True
            granted = self._has_grant(self._origin) is True
        except Exception:
            granted = False
        finally:
            self._checking = False
        return granted and not self._closed and generation == self._generation

    def permission(self):
        with self._lock:
            generation = self._generation
            available = self._allowed(generation)
            if not available:
                self.cancel()
            return {'origin':self._origin,'available':available}

    def offer(self, packet):
        record = validate_browser_selection(packet)
        parsed = urlsplit(record.claims()['source']['url'])
        with self._lock:
            generation = self._generation
            if 'https://' + parsed.netloc != self._origin or not self._allowed(generation):
                raise BrowserSelectionFault()
            result = self._session.prepare(record.claims())
            if not self._allowed(generation):
                self.cancel(); raise BrowserSelectionFault()
            return {'status':'browser-selection-offered','id':result['id'],'authority':'preview-only'}

    def pending(self):
        with self._lock:
            generation = self._generation
            if not self._allowed(generation):
                self.cancel(); return {'status':'browser-selection-unavailable'}
            result = self._session.pending()
            if not self._allowed(generation):
                self.cancel(); return {'status':'browser-selection-unavailable'}
            return result or {'status':'browser-selection-none'}

    def preview_ready(self, identity):
        with self._lock:
            generation = self._generation
            if not self._allowed(generation):
                self.cancel()
                return False
            pending = self._session.pending_identity()
            if not self._allowed(generation):
                self.cancel()
                return False
            return pending is not None and pending == identity

    def confirm(self, identity, human_confirmed, acknowledged):
        with self._lock:
            if not self._allowed(self._generation):
                self.cancel(); raise BrowserSelectionFault()
            return self._session.confirm(identity, human_confirmed, acknowledged)

    def cancel(self, close=False, identity=None):
        with self._lock:
            if identity is not None:
                pending = self._session.pending()
                if pending is None or pending['id'] != identity:
                    return {'status':'browser-selection-stale'}
            self._generation += 1
            self._closed = self._closed or close
            self._session.cancel(close)
            return {'status':'browser-selection-cancelled'}

    def close(self):
        self.cancel(close=True)

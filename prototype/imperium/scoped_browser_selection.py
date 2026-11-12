"""Consent-generation-bound host inbox composition. UNINSTALLED/opt-in only.

All wrapper and consent transitions share ONE RLock, held through confirmation
and atomic admission. Order: receiver -> group -> inbox/session -> broker. NEVER
close a receiver or native service while holding this group's lock. Callbacks
(especially injected clocks) must be non-blocking. No OS/browser/account grant.
"""
import threading
import time

from .browser_read_consent import BrowserReadConsent, BrowserReadConsentFault
from .browser_selection import BrowserSelectionFault
from .browser_selection_inbox import BrowserSelectionInbox


class ScopedBrowserSelection:
    def __init__(self, broker, origin, consent_clock=time.monotonic, preview_clock=None):
        self._lock = threading.RLock()
        self.consent = BrowserReadConsent(origin, consent_clock, lock=self._lock)
        self._origin, self._pending = origin, None
        self._generation, self._working, self._closed = 0, False, False
        self._confirming = None
        self._inbox = BrowserSelectionInbox(broker, origin, self.consent.allowed, preview_clock,
            admission_guard=self._admission_allowed)

    def _admission_allowed(self):
        with self._lock:
            record, generation = self._pending, self._generation
            if record is None or self._confirming is not record or self._closed:
                return False
            allowed = self.consent.allowed(self._origin)
            return (allowed and not self._closed and self._generation == generation
                    and self._pending is record and record[1] == self.consent.generation())

    def _clear(self):
        self._generation += 1
        self._pending = None
        self._inbox.cancel()

    def _permit(self):
        if self._closed or not self.consent.allowed(self._origin):
            self._clear()
            return False
        if self._pending is not None and self._pending[1] != self.consent.generation():
            self._clear()
        return True

    def snapshot(self):
        with self._lock:
            return self.consent.snapshot()

    def issue(self, human_confirmed, acknowledged):
        with self._lock:
            if (self._closed or self._working or human_confirmed is not True
                    or acknowledged is not True):
                raise BrowserReadConsentFault()
            self._working = True
            try:
                self.consent.revoke()
                self._clear()
                return self.consent.issue(human_confirmed, acknowledged)
            finally:
                self._working = False

    def revoke(self):
        with self._lock:
            result = self.consent.revoke()
            self._clear()
            return result

    def revoke_if_current(self, origin, generation):
        with self._lock:
            if type(origin) is not str or origin != self._origin or type(generation) is not int:
                raise BrowserReadConsentFault()
            current = self.consent.snapshot()
            if current.get('phase') != 'active' or current.get('generation') != generation:
                raise BrowserReadConsentFault()
            return self.revoke()

    def issue_if_current(self, generation, human_confirmed, acknowledged):
        """Bind a host-UI decision to its displayed freshness, never identity."""
        with self._lock:
            if type(generation) is not int or generation != self.consent.generation():
                raise BrowserReadConsentFault()
            return self.issue(human_confirmed, acknowledged)

    def permission(self):
        with self._lock:
            if self._working:
                return {'origin':self._origin,'available':False}
            self._working = True
            try:
                return {'origin':self._origin,'available':self._permit()}
            finally:
                self._working = False

    def offer(self, packet):
        with self._lock:
            if self._working:
                raise BrowserSelectionFault()
            self._working = True
            try:
                if not self._permit():
                    raise BrowserSelectionFault()
                generation, epoch = self._generation, self.consent.generation()
                result = self._inbox.offer(packet)
                if (self._closed or generation != self._generation
                        or not self.consent.allowed(self._origin) or epoch != self.consent.generation()):
                    self._clear()
                    raise BrowserSelectionFault()
                self._pending = (result['id'], epoch)
                return result
            finally:
                self._working = False

    def pending(self):
        with self._lock:
            if self._working:
                return {'status':'browser-selection-unavailable'}
            self._working = True
            try:
                if not self._permit():
                    return {'status':'browser-selection-unavailable'}
                result = self._inbox.pending()
                if not self._permit():
                    return {'status':'browser-selection-unavailable'}
                if self._pending is None or result.get('id') != self._pending[0]:
                    return {'status':'browser-selection-none'}
                return result
            finally:
                self._working = False

    def _current_view(self, origin, generation):
        return (type(origin) is str and origin == self._origin and
                type(generation) is int and generation == self.consent.generation())

    def preview_status(self, origin, generation):
        with self._lock:
            if self._working or not self._current_view(origin, generation):
                return {'status':'browser-selection-unavailable'}
            self._working = True
            try:
                if not self._permit():
                    return {'status':'browser-selection-unavailable'}
                pending = self._pending
                ready = pending is not None and self._inbox.preview_ready(pending[0])
                if not self._permit() or not self._current_view(origin, generation):
                    return {'status':'browser-selection-unavailable'}
                return {'status':'browser-selection-readiness-v1', 'ready':ready and self._pending is pending,
                        'generation':generation, 'origin':origin}
            finally:
                self._working = False

    def pending_if_current(self, origin, generation):
        with self._lock:
            if not self._current_view(origin, generation):
                return {'status':'browser-selection-unavailable'}
            result = self.pending()
            if not self._current_view(origin, generation):
                return {'status':'browser-selection-unavailable'}
            return result

    def confirm(self, identity, human_confirmed, acknowledged):
        with self._lock:
            if self._working:
                raise BrowserSelectionFault()
            self._working = True
            try:
                if (not self._permit() or self._pending is None
                        or self._pending[0] != identity):
                    raise BrowserSelectionFault()
                self._confirming = self._pending
                return self._inbox.confirm(identity, human_confirmed, acknowledged)
            finally:
                self._confirming = None
                if self._pending is not None and self._pending[0] == identity:
                    self._pending = None
                self._working = False

    def cancel(self, close=False, identity=None):
        with self._lock:
            if identity is not None and (self._pending is None or identity != self._pending[0]):
                return {'status':'browser-selection-stale'}
            if close:
                self.close()
            else:
                self._clear()
            return {'status':'browser-selection-cancelled'}

    def close(self):
        with self._lock:
            self._closed = True
            self.consent.close()
            self._clear()
            self._inbox.close()

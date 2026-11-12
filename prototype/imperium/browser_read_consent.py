"""Volatile local consent for ONE configured selected-text origin.

Not a Chrome/OS permission, account grant, capture reader or human-identity proof.
Currently UNWIRED. A protected host UI must collect explicit consent; browser and
provider permissions remain separate. No persistence, network, callbacks on grant
changes or background timer. Composition must cancel old inbox previews on revoke.
"""
import math
import threading
import time
from urllib.parse import urlsplit

from .browser_selection import validate_browser_selection


class BrowserReadConsentFault(ValueError):
    def __init__(self):
        super().__init__('browser-read-consent-refused')


class BrowserReadConsent:
    SECONDS = 300

    def __init__(self, origin, clock=time.monotonic, lock=None):
        valid = False
        try:
            if type(origin) is str and callable(clock):
                record = validate_browser_selection({'version':1,'kind':'browser-selection','text':'origin',
                    'source':{'url':origin+'/', 'tab_id':0,'document_id':'origin','received_at_ms':0},
                    'authority':'read-only-source','page':'unverified'})
                parsed = urlsplit(record.claims()['source']['url'])
                valid = origin == 'https://' + parsed.netloc and parsed.path == '/' and origin == origin.lower()
        except Exception:
            pass
        if not valid:
            raise BrowserReadConsentFault()
        self._origin, self._clock = origin, clock
        self._lock = threading.RLock() if lock is None else lock
        self._phase, self._epoch, self._deadline = 'disabled', 0, None
        self._checking, self._last_now = False, None

    def _invalidate(self, phase):
        self._epoch += 1
        self._phase, self._deadline = phase, None

    def _now(self, epoch):
        if self._checking:
            return None
        value = None
        self._checking = True
        try:
            value = self._clock()
        except Exception:
            pass
        finally:
            self._checking = False
        # All decisions occur OUTSIDE the exception handler, retaining no private
        # clock exception as an implicit chained context in a later refusal.
        if epoch != self._epoch:
            return None
        if (type(value) not in (int, float) or not 0 <= value < 1e15 or not math.isfinite(value)
                or (self._last_now is not None and value < self._last_now)):
            self._invalidate('clock-refused')
            return None
        self._last_now = value
        return value

    def issue(self, human_confirmed, acknowledged):
        with self._lock:
            if (human_confirmed is not True or acknowledged is not True
                    or self._checking or self._phase == 'closed'):
                raise BrowserReadConsentFault()
            now = self._now(self._epoch)
            if now is None or self._phase == 'closed':
                raise BrowserReadConsentFault()
            self._epoch += 1
            self._phase, self._deadline = 'active', now + self.SECONDS
            return self._snapshot(now)

    def _snapshot(self, now=None):
        return {'origin':self._origin,'scope':'selected-browser-text',
                'phase':self._phase,'generation':self._epoch,
                'remaining_seconds':max(0, self._deadline-now) if self._deadline is not None and now is not None else 0,
                'authority':'local-consent-only'}

    def snapshot(self):
        with self._lock:
            if self._checking:
                return {'phase':'checking','authority':'local-consent-only'}
            now = None
            if self._phase == 'active':
                epoch = self._epoch
                now = self._now(epoch)
                if now is not None and self._phase == 'active' and now >= self._deadline:
                    self._invalidate('expired')
            return self._snapshot(now)

    def allowed(self, origin):
        with self._lock:
            if type(origin) is not str or origin != self._origin or self._checking:
                return False
            return self.snapshot()['phase'] == 'active'

    def generation(self):
        """Public freshness, NOT authority; no clock callback or phase change."""
        with self._lock:
            return self._epoch

    def revoke(self):
        with self._lock:
            if self._phase != 'closed':
                self._invalidate('revoked')
            return self._snapshot()

    def close(self):
        with self._lock:
            if self._phase != 'closed':
                self._invalidate('closed')

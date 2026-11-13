"""Read-only UTD preparation and an unexposed public-client protocol core.

Existing chat routes perform no grant, installation, fetch or login. The internal
protocol owner requires explicit publisher configuration. Its owned token worker
starts only on an eligible callback/refresh. Protected storage uses an injected backend.

Public institution-linked host is preparation evidence, not authenticated API or
account identity. This application has no OAuth/account connector configured.
"""
import base64
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import parse_qsl, urlencode, urlsplit
from .canvas_read import _origin as _canvas_origin
import math

PROFILE='utd-canvas-connection-options-v1'
SIGN_IN='https://elearning.utdallas.edu/'
CANVAS_ORIGIN='https://utdallas.instructure.com'
EVIDENCE_URL='https://ets.utdallas.edu/elearning-services/canvas-migration/'
_PHASES={'disabled','active','expired','revoked','closed','clock-refused'}


def connection_options(browser_snapshot=None, *, canvas_client=None, native=False):
    state='unavailable'
    v=browser_snapshot
    if (type(v) is dict and v.get('scope')=='selected-browser-text'
            and v.get('authority')=='local-consent-only' and type(v.get('origin')) is str
            and type(v.get('phase')) is str and v['phase'] in _PHASES
            and type(v.get('generation')) is int and v['generation']>=0
            and type(v.get('remaining_seconds')) in (int,float)
            and 0<=v['remaining_seconds']<=300 and math.isfinite(v['remaining_seconds'])
            and (v['phase']!='active' or v['remaining_seconds']>0)):
        origin = canvas_client.origin if canvas_client else (None if native else CANVAS_ORIGIN)
        if v['origin']!=origin:state='different-site'
        else:state='closed' if v['phase']=='closed' else 'configured'
    if native:
        return dict(status='canvas-connection-options', profile='native-canvas-connection-options-v1',
                    canvas_origin=canvas_client.origin if canvas_client else None, browser_reader=state,
                    api_connection='publisher-configured' if canvas_client else 'not-configured')
    return dict(status='canvas-connection-options',profile=PROFILE,
        institution='The University of Texas at Dallas',sign_in_url=SIGN_IN,
        canvas_origin=CANVAS_ORIGIN,origin_evidence_url=EVIDENCE_URL,
        origin_status='institution-linked host; authenticated API unverified',
        browser_reader=state,api_connection='not-configured',account_connected=False,
        permission_issued=False,source_read=False,account_write=False,send_capable=False,effects=[])


# Internal protocol owner for a future native sign-in adapter. It is deliberately
# not reachable through connection_options or the chat HTTP command surface.
# No transport, credential store, sign-in UI or institution config is discovered.

INSTRUCTOR_DISCOVERY_SCOPES = frozenset({
    'url:GET|/api/v1/courses', 'url:GET|/api/v1/courses/:id',
    'url:GET|/api/v1/courses/:course_id/enrollments', 'url:GET|/api/v1/courses/:course_id/users',
})

_READ_SCOPES = frozenset({
    'url:GET|/courses/:course_id/files/:file_id/download',
    'url:GET|/api/v1/courses/:course_id/files/:id',
    'url:GET|/api/v1/calendar_events',
    'url:GET|/api/v1/courses',
    'url:GET|/api/v1/courses/:id',
    'url:GET|/api/v1/courses/:course_id/enrollments',
    'url:GET|/api/v1/courses/:course_id/users',
    'url:GET|/api/v1/courses/:course_id/assignments',
    'url:GET|/api/v1/courses/:course_id/assignments/:id',
})
_TOKEN = re.compile(r'[A-Za-z0-9._~+/\-]+=*\Z')
_OPAQUE = re.compile(r'[\x21-\x7e]{1,4096}\Z')
_IDENTIFIER = re.compile(r'[1-9][0-9]{0,18}\Z')


class CanvasAuthFault(ValueError):
    """Fixed, secret-free failure category; never a provider error description."""


@dataclass(frozen=True)
class CanvasPublicClient:
    """Publisher input, not a user setting or evidence of institution enablement."""
    origin: str
    client_id: str
    callback: str
    scopes: tuple

    def __post_init__(self):
        try:
            _canvas_origin(self.origin)
            if type(self.client_id) is not str or not _IDENTIFIER.fullmatch(self.client_id):
                raise ValueError()
            if type(self.callback) is not str or len(self.callback) > 512 or not self.callback.isascii():
                raise ValueError()
            p = urlsplit(self.callback)
            # Associated HTTPS callback only for this implementation slice.
            # Canonical origin and simple exact path avoid URL normalization aliases.
            _canvas_origin('https://' + (p.hostname or ''))
            if (p.scheme != 'https' or p.netloc != p.hostname or not p.path.startswith('/')
                    or not re.fullmatch(r'/[A-Za-z0-9/_-]+', p.path)
                    or '//' in p.path or p.query or p.fragment
                    or self.callback != 'https://' + p.hostname + p.path):
                raise ValueError()
            if (type(self.scopes) is not tuple or not self.scopes
                    or any(type(s) is not str or s not in _READ_SCOPES for s in self.scopes)
                    or len(set(self.scopes)) != len(self.scopes)
                    or ('url:GET|/courses/:course_id/files/:file_id/download' in self.scopes
                        and 'url:GET|/api/v1/courses/:course_id/files/:id' not in self.scopes)):
                raise ValueError()
        except Exception:
            raise CanvasAuthFault('canvas-client-configuration') from None


@dataclass(frozen=True, repr=False)
class _CanvasCredential:
    access: str
    refresh: str
    user_id: str
    expires_at: float


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _token_response(raw, started):
    try:
        if type(raw) is not bytes or not 1 <= len(raw) <= 16384:
            raise ValueError()
        obj = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if type(obj) is not dict or obj.get('token_type') != 'Bearer':
            raise ValueError()
        for key in ('access_token', 'refresh_token'):
            if (type(obj.get(key)) is not str or not 1 <= len(obj[key]) <= 4096
                    or not _TOKEN.fullmatch(obj[key])):
                raise ValueError()
        duration, user = obj.get('expires_in'), obj.get('user')
        if type(duration) is not int or not 1 <= duration <= 86400 or type(user) is not dict:
            raise ValueError()
        user_id = user.get('id')
        if type(user_id) is not int or not 1 <= user_id <= 2**63-1:
            raise ValueError()
        return _CanvasCredential(obj['access_token'], obj['refresh_token'], str(user_id), started + duration)
    except Exception:
        raise CanvasAuthFault('canvas-token-response') from None


class CanvasExactItemStore:
    """Serialize cooperating writers over one publisher-owned item namespace.

    Every writer must use the same private directory and fixed lock. The
    trusted driver owns exact-item identity, uniqueness and protected I/O.
    Only the empty lock file is written here. Contention fails without waiting.
    """

    _LOCK = 'canvas-refresh.lock'
    _LOCATOR = r'canvas-refresh-v1:[a-f0-9]{64}'

    def __init__(self, directory, items):
        self._directory = directory
        self._items = items

    @staticmethod
    def _value(raw):
        if raw is not None and (type(raw) is not bytes or not 1 <= len(raw) <= 8192):
            raise ValueError()
        return raw

    def _operate(self, locator, action):
        from .native_configuration import _directory, _regular_private

        try:
            if type(locator) is not str or not re.fullmatch(self._LOCATOR, locator):
                raise ValueError()
            directory = _directory(self._directory)
            try:
                lock = os.open(self._LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                               0o600, dir_fd=directory)
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    info = os.fstat(lock)
                    entry = os.stat(self._LOCK, dir_fd=directory, follow_symlinks=False)
                    if (not _regular_private(info) or info.st_size != 0
                            or (entry.st_dev, entry.st_ino) != (info.st_dev, info.st_ino)):
                        raise ValueError()
                    return action(self._value(self._items.read(locator)))
                finally:
                    os.close(lock)
            finally:
                os.close(directory)
        except Exception:
            pass
        raise CanvasAuthFault('canvas-protected-item-unavailable')

    def read(self, locator):
        return self._operate(locator, self._value)

    def compare_and_swap(self, locator, old, new):
        self._value(old)
        self._value(new)

        def replace(current):
            if current != old:
                return False
            if new is None:
                return current is None or self._items.delete(locator) is True
            if current is None:
                return self._items.create(locator, new) is True
            return self._items.update(locator, new) is True

        return self._operate(locator, replace)


class GmailExactItemStore(CanvasExactItemStore):
    """Use a separate lock and locator family for the signed Gmail owner."""
    _LOCK = 'gmail-sender.lock'
    _LOCATOR = r'gmail-sender-v1:[a-f0-9]{64}'


class CanvasProtectedRefresh:
    """Service-only rotation protocol for one app-owned protected record.

    The backend must implement bounded exact-item read and atomic
    compare_and_swap(locator, old_bytes, new_bytes). None means absence.
    The locator lives within the backend's publisher-controlled namespace.
    A durable in-flight marker deliberately contains no replayable credential.
    """

    def __init__(self, client, user_id, backend, admitted):
        if (type(client) is not CanvasPublicClient or type(user_id) is not str
                or not _IDENTIFIER.fullmatch(user_id) or int(user_id) > 2**63-1
                or not callable(admitted)):
            raise CanvasAuthFault('canvas-protected-configuration')
        self._client = client
        self._user_id = user_id
        self._backend = backend
        self._admitted = admitted
        self._binding = (client.origin, client.client_id, client.callback, client.scopes, user_id)
        self._locator = self.item_locator(client, user_id)

    @staticmethod
    def item_locator(client, user_id):
        binding = (client.origin, client.client_id, client.callback, client.scopes, user_id)
        encoded = json.dumps(binding, separators=(',', ':')).encode('ascii')
        return 'canvas-refresh-v1:' + hashlib.sha256(encoded).hexdigest()

    def _require(self, operation):
        if self._admitted(self._binding, operation) is not True:
            raise CanvasAuthFault('canvas-protected-admission')

    def _record(self, phase, refresh=None):
        value = dict(profile='canvas-protected-refresh-v1', locator=self._locator,
                     revision=secrets.token_hex(16), phase=phase)
        if phase == 'ready':
            value['refresh'] = refresh
        return json.dumps(value, sort_keys=True, separators=(',', ':')).encode('ascii')

    def _decode(self, raw):
        if type(raw) is not bytes or not 1 <= len(raw) <= 8192:
            raise ValueError()
        value = json.loads(raw.decode('ascii'), object_pairs_hook=_unique_object)
        keys = {'profile', 'locator', 'revision', 'phase'}
        if (type(value) is not dict or value.get('profile') != 'canvas-protected-refresh-v1'
                or value.get('locator') != self._locator
                or not re.fullmatch('[a-f0-9]{32}', value.get('revision', ''))):
            raise ValueError()
        if value.get('phase') == 'in-flight' and set(value) == keys:
            return None
        refresh = value.get('refresh')
        if (value.get('phase') != 'ready' or set(value) != keys | {'refresh'}
                or type(refresh) is not str or not 1 <= len(refresh) <= 4096
                or not _TOKEN.fullmatch(refresh)):
            raise ValueError()
        return refresh

    def _replace(self, expected, replacement):
        if self._backend.compare_and_swap(self._locator, expected, replacement) is not True:
            raise CanvasAuthFault('canvas-protected-race')

    def _remember(self, credential, *, current=None):
        """Create an absent slot following separate retention admission."""
        failed = False
        try:
            self._require('retain-refresh')
            if (type(credential) is not _CanvasCredential or credential.user_id != self._user_id
                    or type(credential.refresh) is not str or not 1 <= len(credential.refresh) <= 4096
                    or not _TOKEN.fullmatch(credential.refresh)):
                raise ValueError()
            if current is not None and current() is not True:
                raise CanvasAuthFault('canvas-protected-stale')
            self._replace(None, self._record('ready', credential.refresh))
        except Exception:
            failed = True
        if failed:
            raise CanvasAuthFault('canvas-protected-retention-unavailable')

    def forget(self):
        """Remove one exact local record after independent deletion admission."""
        failed = False
        try:
            self._require('forget-refresh')
            raw = self._backend.read(self._locator)
            if raw is not None:
                self._decode(raw)  # Refuse ambiguous or cross-item matches.
                self._require('forget-refresh')
                self._replace(raw, None)
        except Exception:
            failed = True
        if failed:
            raise CanvasAuthFault('canvas-protected-forget-unavailable')

    def _rotate(self, exchange, *, cancel, timeout, clock=time.monotonic):
        """Return new credential to the service only after the protected commit."""
        def remaining():
            now = clock()
            if (type(now) not in (int, float) or not math.isfinite(now) or now < started
                    or cancel.is_set() or now >= deadline):
                raise CanvasAuthFault('canvas-protected-deadline')
            return deadline - now

        credential = None
        failed = False
        try:
            started = clock()
            if (type(started) not in (int, float) or not math.isfinite(started)
                    or type(timeout) not in (int, float) or not 0 < timeout <= 30):
                raise ValueError()
            deadline = started + timeout
            self._require('rotate-refresh')
            remaining()
            raw = self._backend.read(self._locator)
            refresh = self._decode(raw)
            if refresh is None:
                raise CanvasAuthFault('canvas-protected-reconnect')
            marker = self._record('in-flight')
            self._require('rotate-refresh')
            remaining()
            self._replace(raw, marker)
            self._require('rotate-refresh')
            fields = dict(grant_type='refresh_token', client_id=self._client.client_id,
                          redirect_uri=self._client.callback, refresh_token=refresh)
            credential = _token_response(
                exchange(self._client.origin, fields, cancel=cancel, timeout=remaining()), started)
            if credential.user_id != self._user_id or hmac.compare_digest(credential.refresh, refresh):
                raise ValueError()
            self._require('rotate-refresh')
            remaining()
            self._replace(marker, self._record('ready', credential.refresh))
            self._require('rotate-refresh')
            remaining()
        except Exception:
            failed = True
        if failed:
            raise CanvasAuthFault('canvas-protected-refresh-unavailable')
        return credential


class CanvasPublicAuthorization:
    """Process-memory PKCE/rotation lifecycle, NOT a connected application feature.

    The trusted exchange(origin, fields, cancel=event, timeout=seconds) must POST only the
    fixed /login/oauth2/token endpoint, protect TLS and bound/cancel its I/O.
    This core signals cancellation and checks eligibility before/after I/O; it
    cannot contain a supplied callback or recall dispatch. The default adapter
    owns a bounded process. Construction alone starts no I/O.
    Its snapshot is technical state, never read/processing/learning/action consent.
    Python references are excluded on disconnect, not securely erased. Tokens
    have no public accessor. The protected path requires a trusted backend and policy.
    """
    def __init__(self, client, exchange=None, *, _clock=time.monotonic):
        if (type(client) is not CanvasPublicClient or not callable(_clock)
                or (exchange is not None and not callable(exchange))):
            raise CanvasAuthFault('canvas-auth-configuration')
        self._owned_exchange = None
        if exchange is None:
            from .canvas_read_process import CanvasTokenProcessTransport
            self._owned_exchange = CanvasTokenProcessTransport(client)
            exchange = self._owned_exchange
        self._client, self._exchange, self._clock = client, exchange, _clock
        self._lock = threading.RLock()
        self._generation, self._phase, self._closed = 0, 'disconnected', False
        self._pending = self._credential = self._connection = None
        self._last_clock = None
        self._active_event = None
        self._read_event = None
        self._pdf_transport = None
        self._protected_refresh = None

    def _cancel_active(self):
        if self._read_event is not None:
            self._read_event.set()
        if self._active_event is not None:
            self._active_event.set()
            self._active_event = None

    def _now(self):
        try:
            now = self._clock()
            if (type(now) not in (int, float) or not math.isfinite(now)
                    or (self._last_clock is not None and now < self._last_clock)):
                raise ValueError()
        except Exception:
            self._pending = self._credential = self._connection = None
            self._protected_refresh = None
            self._cancel_active()
            self._generation += 1
            self._phase = 'clock-refused'
            raise CanvasAuthFault('canvas-auth-clock') from None
        self._last_clock = now
        return now

    def _expected(self, generation):
        if self._closed or type(generation) is not int or generation != self._generation:
            raise CanvasAuthFault('canvas-auth-stale')

    def snapshot(self):
        with self._lock:
            now = self._now()
            if self._pending is not None and now >= self._pending[3]:
                self._pending = None
                self._phase = 'expired'
            # Access expiry requires refresh, not proof that the refresh grant died.
            if self._phase == 'connected' and now >= self._credential.expires_at:
                self._phase = 'refresh-required'
            return dict(profile='canvas-public-auth-state-v1', origin=self._client.origin,
                generation=self._generation, phase=self._phase,
                authority='technical OAuth lifecycle only; no local processing grant',
                connection_id=self._connection,
                user_id=self._credential.user_id if self._credential else None,
                identity='provider token-response user ID; real-world person unverified',
                credential_retention=('access in process memory; protected refresh configured'
                                      if self._protected_refresh else
                                      'process memory only; no secure-erasure claim'),
                requested_scopes=list(self._client.scopes),
                scope_evidence='requested scopes only; provider-effective scope unverified',
                account_read=False, processing=False, learning=False, action_authority=False)

    def begin(self, *, expected_generation, human_confirmed):
        if human_confirmed is not True:
            raise CanvasAuthFault('canvas-auth-confirmation')
        with self._lock:
            self._expected(expected_generation)
            if self._credential is not None or self._phase == 'refreshing':
                raise CanvasAuthFault('canvas-auth-disconnect-first')
            now = self._now()
            self._generation += 1
            self._cancel_active()
            state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            self._pending = (self._generation, state, verifier, now + 300)
            self._protected_refresh = None
            self._phase = 'authorizing'
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
            params = dict(client_id=self._client.client_id, response_type='code',
                redirect_uri=self._client.callback, state=state,
                scope=' '.join(self._client.scopes), code_challenge=challenge,
                code_challenge_method='S256')
            return dict(generation=self._generation,
                authorization_url=self._client.origin + '/login/oauth2/auth?' + urlencode(params))

    def complete(self, callback_url):
        try:
            if (type(callback_url) is not str or len(callback_url) > 8192
                    or not callback_url.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in callback_url)):
                raise ValueError()
            p = urlsplit(callback_url)
            if ('#' in callback_url or p.scheme + '://' + p.netloc + p.path != self._client.callback
                    or re.search(r'%(?![0-9A-Fa-f]{2})', p.query)):
                raise ValueError()
            pairs = parse_qsl(p.query, keep_blank_values=True, strict_parsing=True,
                              encoding='utf-8', errors='strict', max_num_fields=4)
            values = _unique_object(pairs)
            if (set(values) != {'state', 'code'} and
                    not ({'state', 'error'} <= set(values) <= {'state', 'error', 'error_description', 'error_uri'})):
                raise ValueError()
            if (type(values.get('state')) is not str or len(values['state']) != 43
                    or not re.fullmatch(r'[A-Za-z0-9_-]{43}', values['state'])):
                raise ValueError()
            if 'code' in values and not _OPAQUE.fullmatch(values['code']):
                raise ValueError()
        except Exception:
            invalid_callback = True
        else:
            invalid_callback = False
        if invalid_callback:
            raise CanvasAuthFault('canvas-auth-callback')
        with self._lock:
            now = self._now()
            pending = self._pending
            if (self._closed or pending is None or self._phase != 'authorizing'
                    or not hmac.compare_digest(pending[1], values['state'])):
                raise CanvasAuthFault('canvas-auth-stale')
            self._pending = None             # one use, before token dispatch
            if now >= pending[3]:
                self._phase = 'expired'
                raise CanvasAuthFault('canvas-auth-expired')
            if 'error' in values:
                self._phase = 'declined'      # do not return provider-supplied prose
                return self.snapshot()
            self._phase = 'exchanging'
            generation = self._generation
            fields = dict(grant_type='authorization_code', client_id=self._client.client_id,
                redirect_uri=self._client.callback, code=values['code'], code_verifier=pending[2])
            deadline = min(pending[3], now + 30)
        return self._perform(generation, 'exchanging', fields, now, deadline, None)

    def retain_protected(self, protected, *, expected_generation, connection_id):
        """Save one current refresh credential after independent retention admission."""
        if type(protected) is not CanvasProtectedRefresh or protected._client != self._client:
            raise CanvasAuthFault('canvas-protected-configuration')
        with self._lock:
            self._expected(expected_generation)
            credential = self._credential

            def current():
                return (not self._closed and self._generation == expected_generation
                        and type(connection_id) is str and self._connection == connection_id
                        and self._phase == 'connected' and credential is not None
                        and self._credential is credential and credential.user_id == protected._user_id
                        and self._protected_refresh is None and self._now() < credential.expires_at)

            if not current():
                raise CanvasAuthFault('canvas-protected-retention-unavailable')
            protected._remember(credential, current=current)
            self._protected_refresh = protected
            return self.snapshot()

    def forget_protected(self, protected, *, expected_generation):
        """Remove one approved saved record without disconnecting another account."""
        if type(protected) is not CanvasProtectedRefresh or protected._client != self._client:
            raise CanvasAuthFault('canvas-protected-configuration')
        with self._lock:
            self._expected(expected_generation)
            if self._phase in ('authorizing', 'exchanging', 'refreshing'):
                raise CanvasAuthFault('canvas-protected-forget-unavailable')
            protected.forget()
            active = self._protected_refresh
            if active is not None and active._user_id == protected._user_id:
                self._protected_refresh = None

    def resume_protected(self, protected, *, expected_generation):
        """Trusted service-only resume of an independently admitted saved slot."""
        if type(protected) is not CanvasProtectedRefresh or protected._client != self._client:
            raise CanvasAuthFault('canvas-protected-configuration')
        with self._lock:
            self._expected(expected_generation)
            if (self._credential is not None or self._pending is not None
                    or self._phase in ('exchanging', 'refreshing')):
                raise CanvasAuthFault('canvas-protected-resume-unavailable')
            self._now()
            self._generation += 1
            self._phase = 'refreshing'
            self._protected_refresh = protected
            generation = self._generation
        return self._perform_protected(generation, protected)

    def refresh(self, *, expected_generation):
        with self._lock:
            self._expected(expected_generation)
            now = self._now()
            credential = self._credential
            if credential is None or self._phase not in ('connected', 'refresh-required'):
                raise CanvasAuthFault('canvas-auth-refresh-unavailable')
            self._cancel_active()
            self._credential = None
            self._phase = 'refreshing'
            generation = self._generation
            protected = self._protected_refresh
        if protected is not None:
            return self._perform_protected(generation, protected)
        fields = dict(grant_type='refresh_token', client_id=self._client.client_id,
                      redirect_uri=self._client.callback, refresh_token=credential.refresh)
        return self._perform(generation, 'refreshing', fields, now, now + 30, credential.user_id)

    def _perform_protected(self, generation, protected):
        with self._lock:
            self._expected(generation)
            if self._phase != 'refreshing' or self._protected_refresh is not protected:
                raise CanvasAuthFault('canvas-auth-stale')
            event = threading.Event()
            self._active_event = event
        credential = None
        try:
            credential = protected._rotate(self._exchange, cancel=event, timeout=30, clock=self._clock)
        except CanvasAuthFault:
            pass
        with self._lock:
            if self._active_event is event:
                self._active_event = None
            now = self._now()
            self._expected(generation)
            if credential is None or event.is_set() or now >= credential.expires_at:
                self._credential = self._connection = None
                self._phase = 'reconnect-required'
                self._protected_refresh = None
                raise CanvasAuthFault('canvas-protected-refresh-unavailable')
            self._credential = credential
            if self._connection is None:
                self._connection = secrets.token_urlsafe(24)
            self._phase = 'connected'
            return self.snapshot()

    def _perform(self, generation, phase, fields, started, deadline, prior_user):
        # Recheck immediately before calling the trusted adapter. Actual network
        # dispatch/cancellation still belongs to that adapter, not this lock.
        with self._lock:
            self._expected(generation)
            if self._phase != phase:
                raise CanvasAuthFault('canvas-auth-stale')
            remaining = deadline - self._now()
            if remaining <= 0:
                self._phase = 'reconnect-required'
                raise CanvasAuthFault('canvas-auth-exchange-unavailable')
            event = threading.Event()
            self._active_event = event
        failed, credential = False, None
        try:
            credential = _token_response(self._exchange(self._client.origin, fields,
                cancel=event, timeout=min(30.0, remaining)), started)
            if prior_user is not None and (credential.user_id != prior_user
                    or hmac.compare_digest(credential.refresh, fields['refresh_token'])):
                raise CanvasAuthFault('canvas-token-account')
        except Exception:
            failed = True
        # Raise only after leaving the exception handler: provider errors and
        # tokens must not become the context of the public fixed fault.
        with self._lock:
            if self._active_event is event:
                self._active_event = None
            now = self._now()
            self._expected(generation)
            if self._phase != phase:
                raise CanvasAuthFault('canvas-auth-stale')
            if failed or event.is_set() or now >= deadline or now >= credential.expires_at:
                self._credential = self._connection = None
                self._phase = 'reconnect-required'
                raise CanvasAuthFault('canvas-auth-exchange-unavailable')
            self._credential = credential
            if prior_user is None:
                self._connection = secrets.token_urlsafe(24)
            self._phase = 'connected'
            return self.snapshot()

    def read_assignment_instructions(self, course_id, assignment_id, *, connection_id,
                                     generation, user_id, admitted, cancel=None, _transport=None, planning_preview=False):
        """Read one exact assignment under a current local tutoring admission."""
        from .canvas_assignment import extract_canvas_assignment_instructions

        def decode(page):
            result = extract_canvas_assignment_instructions(page.content, include_planning_claims=planning_preview)
            _, _, _, _, course, _, assignment = page.request_path.split('/')
            if (result['status'] == 'extracted' and result['course_id'] == course
                    and result['assignment_id'] == assignment):
                return result

        return self._read_admitted('assignment', course_id, assignment_id,
            scope='url:GET|/api/v1/courses/:course_id/assignments/:id',
            purpose='local-assignment-planning-preview' if planning_preview else 'local-tutoring',
            fault='canvas-assignment-read-unavailable', decode=decode, connection_id=connection_id,
            generation=generation, user_id=user_id, admitted=admitted, cancel=cancel, _transport=_transport)

    @contextmanager
    def assignment_account(self, *, expected_connection, expected_generation):
        """Hold the current Canvas identity stable during a local store transaction."""
        with self._lock:
            state = self.snapshot()
            if (state['phase'] != 'connected' or state['connection_id'] != expected_connection
                    or type(expected_generation) is not int or state['generation'] != expected_generation
                    or 'url:GET|/api/v1/courses/:course_id/assignments/:id' not in self._client.scopes):
                raise CanvasAuthFault('canvas-assignment-account-unavailable')
            binding = CanvasProtectedRefresh.item_locator(self._client, state['user_id']).split(':', 1)[1]
            yield state, binding

    def read_assignment_for_retention(self, course_id, assignment_id, *, connection_id,
                                      generation, user_id, admitted, cancel=None, _transport=None):
        """Project the minimum metadata for one independently approved local save."""
        from .canvas_assignment import decode_canvas_assignment

        def decode(page):
            result = decode_canvas_assignment(page.content)
            if result['status'] != 'canvas-assignment-snapshot':
                return None
            assignment = result['assignment']
            if (assignment['course_id'], assignment['id']) != (course_id, assignment_id):
                return None
            due = result['fields']['/due_at']
            return dict(resource_sha256=result['resource_sha256'], title=assignment['name'],
                        due_state=due['state'], due_at=due.get('value'))

        return self._read_admitted('assignment', course_id, assignment_id,
            scope='url:GET|/api/v1/courses/:course_id/assignments/:id',
            purpose='retain-assignment-for-local-planning',
            fault='canvas-assignment-retention-read-unavailable', decode=decode,
            connection_id=connection_id, generation=generation, user_id=user_id,
            admitted=admitted, cancel=cancel, _transport=_transport)

    def read_enrolled_courses(self, *, connection_id, generation, user_id, admitted, course_clue=None,
                              cancel=None, _transport=None):
        """Read one bounded course-list page for local instructor discovery."""
        from .canvas_instructors import canvas_course_claims, canvas_course_matcher

        matches = canvas_course_matcher(course_clue) if course_clue is not None else None

        def decode(page):
            result = canvas_course_claims(page.content)
            if result['status'] == 'canvas-course-claims':
                if matches is not None:
                    result['courses'] = [row for row in result['courses'] if matches(
                        row['fields']['course_code'].get('value') or '',
                        row['fields']['name'].get('value') or '')]
                result['coverage'] = page.coverage
                result['authority'] = 'course claims returned for the connected Canvas principal'
                return result

        return self._read_admitted('courses', None, None, scope='url:GET|/api/v1/courses',
            purpose='local-instructor-discovery', fault='canvas-course-read-unavailable', decode=decode,
            connection_id=connection_id, generation=generation, user_id=user_id, admitted=admitted,
            cancel=cancel, _transport=_transport)

    def read_course_assignments(self, course_id, *, connection_id, generation, user_id,
                                admitted, cancel=None, _transport=None, assignment_page=None,
                                assignment_search=None):
        """Project one admitted assignment-list page to titles and IDs only."""
        from .canvas_instructors import _load
        from .canvas_assignment import _identity, _string
        expected = _identity(course_id)[0]

        def decode(page):
            rows = _load(page.content, list)
            if len(rows) > 10:
                raise ValueError('Canvas assignment page exceeded its bound')
            seen, matches = set(), []
            for row in rows:
                assignment = _identity(row['id'])[0]
                if assignment in seen or _identity(row['course_id'])[0] != expected:
                    raise ValueError('Canvas assignment page is inconsistent')
                title = _string(row['name'], 256)
                if any(ord(char) < 32 or 127 <= ord(char) < 160 for char in title):
                    raise ValueError('Canvas assignment title contains controls')
                seen.add(assignment)
                matches.append(dict(assignment_id=assignment, title=title))
            return dict(matches=matches, next_page=page.next_page)

        result = self._read_admitted('course-assignments',course_id,None,
            scope='url:GET|/api/v1/courses/:course_id/assignments', purpose='local-assignment-discovery',
            fault='canvas-assignment-list-unavailable', decode=decode, connection_id=connection_id,
            generation=generation, user_id=user_id, admitted=admitted, cancel=cancel, _transport=_transport,
            assignment_page=assignment_page, assignment_search=assignment_search)
        return result['matches'], result['next_page']

    def read_course_assignment_deadlines(self, course_id, *, start_day, end_day, zone,
                                         connection_id, generation, user_id, admitted,
                                         cancel=None, _transport=None, assignment_page=None):
        """Read one course deadline page for the distinct reviewed agenda purpose."""
        from .canvas_assignment import canvas_deadline_window, project_canvas_deadline_page
        canvas_deadline_window(start_day, end_day, zone)
        approved_window = (start_day, end_day, zone)
        if not callable(admitted):
            raise CanvasAuthFault('canvas-assignment-deadlines-unavailable')

        def current(*request):
            return admitted(*request, approved_window) is True

        def decode(page):
            view = project_canvas_deadline_page(page.content, course_id, start_day, end_day, zone)
            view['next_page'] = page.next_page
            return view

        return self._read_admitted('course-assignments', course_id, None,
            scope='url:GET|/api/v1/courses/:course_id/assignments',
            purpose='local-assignment-deadline-agenda',
            fault='canvas-assignment-deadlines-unavailable', decode=decode,
            connection_id=connection_id, generation=generation, user_id=user_id,
            admitted=current, cancel=cancel, _transport=_transport, assignment_page=assignment_page)

    def read_course_syllabus(self, course_id, *, connection_id, generation, user_id,
                             admitted, cancel=None, _transport=None, allow_missing=False):
        """Read the syllabus of one explicitly admitted course."""
        from .canvas_instructors import canvas_syllabus_text

        def decode(page):
            result = canvas_syllabus_text(page.content, allow_missing=allow_missing)
            expected = page.request_path.split('?')[0].rsplit('/', 1)[-1]
            if result['status'] in ('extracted', 'syllabus-unavailable') and result['course_id'] == expected:
                if ('url:GET|/api/v1/courses/:course_id/files/:id' in self._client.scopes
                        and result['status'] == 'extracted'):
                    from .canvas_syllabus_file import syllabus_file_references
                    files = syllabus_file_references(page.content, client=self._client, course_id=course_id)
                    result['file_references'] = [row['file_id'] for row in files['references']]
                return result

        return self._read_admitted('course-syllabus', course_id, None,
            scope='url:GET|/api/v1/courses/:id', purpose='local-instructor-discovery',
            fault='canvas-syllabus-read-unavailable', decode=decode, connection_id=connection_id,
            generation=generation, user_id=user_id, admitted=admitted, cancel=cancel, _transport=_transport)

    def read_course_file_metadata(self, course_id, file_id, *, connection_id, generation, user_id,
                                  admitted, cancel=None, _transport=None):
        from .canvas_syllabus_file import syllabus_file_metadata

        def decode(page):
            return syllabus_file_metadata(page.content, client=self._client, course_id=course_id, file_id=file_id)

        return self._read_admitted('course-file-metadata', course_id, None,
            scope='url:GET|/api/v1/courses/:course_id/files/:id', purpose='local-syllabus-file-metadata',
            fault='canvas-syllabus-file-unavailable', decode=decode, connection_id=connection_id,
            generation=generation, user_id=user_id, admitted=admitted, cancel=cancel,
            _transport=_transport, file_id=file_id)

    def read_course_file_bytes(self, course_id, file_id, *, metadata, metadata_sha256,
                               connection_id, generation, user_id, admitted, cancel=None, _transport=None):
        """Exact reviewed PDF bytes for the private owner; no default route or renderer access."""
        from .canvas_file_download import BODY_CAP, DOWNLOAD_SCOPE, CanvasFileProcessTransport, _pdf_response, download_path
        from .canvas_syllabus_file import check_file_metadata
        fault='canvas-file-bytes-unavailable'
        origin=self._client.origin
        try:
            path=download_path(course_id,file_id)
            check_file_metadata(metadata,origin=origin)
            size=metadata['declared_size']
            if (metadata['source_sha256']!=metadata_sha256 or metadata['course_id']!=course_id or metadata['file_id']!=file_id or
                    metadata['access']!='reported-available' or metadata['declared_mime']!='application/pdf' or not 5<=size<=BODY_CAP or
                    DOWNLOAD_SCOPE not in self._client.scopes or not callable(admitted) or type(user_id) is not str or
                    type(connection_id) is not str or (cancel is not None and type(cancel) is not threading.Event)):
                raise ValueError()
        except Exception:raise CanvasAuthFault(fault) from None
        event=cancel if cancel is not None else threading.Event()
        with self._lock:
            self._expected(generation)
            credential=self._credential
            if (self._phase!='connected' or credential is None or user_id!=credential.user_id or connection_id!=self._connection or
                    self._read_event is not None or not self.file_cleanup_confirmed() or event.is_set() or self._now()>=credential.expires_at):
                raise CanvasAuthFault(fault)
            self._read_event=event

        def active():
            with self._lock:
                return (not self._closed and self._generation==generation and self._connection==connection_id and
                        self._phase=='connected' and self._credential is credential and self._read_event is event and
                        not event.is_set() and self._now()<credential.expires_at)

        def current():
            return active() and admitted(origin,user_id,connection_id,generation,DOWNLOAD_SCOPE,path,
                                         'local-syllabus-file-bytes',metadata_sha256,size) is True and active()

        transport=None;content=None;ok=False
        try:
            if not current():raise ValueError()
            transport=_transport if _transport is not None else CanvasFileProcessTransport()
            with self._lock:self._pdf_transport=transport
            if not current():raise ValueError()
            _,_,_,content=_pdf_response(*transport.read(origin,path,credential.access,5,cancel=event))
            ok=len(content)==size and current()
        except Exception:pass
        finally:
            clean=False
            try:
                if transport is not None:
                    transport.close()
                    clean=transport.cleanup_confirmed() is True
                ok=ok and clean and current()
            except Exception:ok=False
            finally:
                with self._lock:
                    try:ok=ok and active()
                    finally:
                        if clean:self._pdf_transport=None
                        self._read_event=None
        if not ok:raise CanvasAuthFault(fault)
        return content

    def file_cleanup_confirmed(self):
        with self._lock:
            transport=self._pdf_transport
        if transport is None:return True
        try:return transport.cleanup_confirmed() is True
        except Exception:return False

    def read_course_instructors(self, course_id, *, connection_id, generation, user_id,
                                admitted, cancel=None, _transport=None):
        """Join one admitted course and bounded pages of teacher evidence."""
        from .canvas_instructors import canvas_instructor_claims
        from .canvas_read import _path

        purpose = 'local-instructor-discovery'
        fault = 'canvas-instructor-read-unavailable'
        scopes = {
            'course': 'url:GET|/api/v1/courses/:id',
            'teacher-enrollments': 'url:GET|/api/v1/courses/:course_id/enrollments',
            'teacher-users': 'url:GET|/api/v1/courses/:course_id/users',
        }
        origin = self._client.origin
        paths = {operation: _path(operation, course_id) for operation in scopes}
        event = threading.Event() if cancel is None else cancel
        if type(event) is not threading.Event or not callable(admitted):
            raise CanvasAuthFault(fault)

        def permits_all():
            return (not event.is_set() and all(
                scope in self._client.scopes and admitted(
                    origin, user_id, connection_id, generation, scope, paths[operation], purpose) is True
                for operation, scope in scopes.items()))

        def current():
            state = self.snapshot()
            return (state['phase'] == 'connected' and state['generation'] == generation
                    and state['connection_id'] == connection_id and state['user_id'] == user_id)

        failed = False
        try:
            if not current() or not permits_all():
                raise ValueError()
            pages = {}
            for operation, scope in scopes.items():
                pages[operation] = self._read_admitted(
                    operation, course_id, None, scope=scope, purpose=purpose, fault=fault,
                    decode=lambda page: {'content': page.content}, connection_id=connection_id,
                    generation=generation, user_id=user_id,
                    admitted=lambda *_: permits_all(), cancel=event, _transport=_transport)
            result = canvas_instructor_claims(*(pages[operation]['content'] for operation in scopes))
            if (result['status'] != 'canvas-instructor-claims'
                    or result['course_id'] != paths['course'].rsplit('/', 1)[-1]
                    or not permits_all() or not current() or event.is_set()):
                raise ValueError()
            result['acquisition'] = [pages[operation]['acquisition'] for operation in scopes]
            result['coverage'] = 'one bounded page per source; pagination and section applicability unresolved'
            result['authority'] = 'Canvas claims acquired for the connected principal'
        except Exception:
            failed = True
        if failed:
            raise CanvasAuthFault(fault)
        return result

    def read_student_sections(self, course_id, *, connection_id, generation, user_id,
                              admitted, cancel=None, _transport=None):
        from .canvas_instructors import canvas_student_sections
        from .canvas_read import _path

        course = _path('course', course_id).rsplit('/', 1)[-1]

        def decode(page):
            return canvas_student_sections(page.content, course, user_id)

        return self._read_admitted('student-enrollments', course_id, None,
            scope='url:GET|/api/v1/courses/:course_id/enrollments', purpose='local-instructor-discovery',
            fault='canvas-student-section-unavailable', decode=decode, connection_id=connection_id,
            generation=generation, user_id=user_id, admitted=admitted, cancel=cancel, _transport=_transport)

    def read_course_calendar(self, course_id, day, *, connection_id, generation, user_id,
                             admitted, cancel=None, _transport=None, course_time_zone=None, section_id=None):
        from .canvas_assignment import _identity
        from .canvas_instructors import canvas_course_calendar

        section = _identity(section_id)[0] if section_id is not None else None

        def decode(page):
            return canvas_course_calendar(page.content, _identity(course_id)[0], day, course_time_zone, section)

        return self._read_admitted('course-calendar', course_id, None,
            scope='url:GET|/api/v1/calendar_events', purpose='local-class-date-evidence',
            fault='canvas-calendar-read-unavailable', connection_id=connection_id,
            generation=generation, user_id=user_id, admitted=admitted, cancel=cancel,
            decode=decode,
            _transport=_transport, calendar_day=day, course_time_zone=course_time_zone)

    def _read_admitted(self, read_operation, course_id, assignment_id, *, scope, purpose, fault,
                       decode, connection_id, generation, user_id, admitted, cancel, _transport, calendar_day=None, course_time_zone=None, file_id=None, assignment_page=None,
                       assignment_search=None):
        from .canvas_read import CanvasReadClient, _path

        path_options = {'user_id': user_id} if read_operation == 'student-enrollments' else {}
        if file_id is not None:
            path_options['file_id'] = file_id
        if assignment_page is not None:
            path_options['assignment_page'] = assignment_page
        if assignment_search is not None:
            path_options['assignment_search'] = assignment_search
        if calendar_day is not None:
            path_options.update(calendar_day=calendar_day, course_time_zone=course_time_zone)
        path = _path(read_operation, course_id, assignment_id, **path_options)
        origin = self._client.origin
        if (not callable(admitted) or type(user_id) is not str
                or type(connection_id) is not str or scope not in self._client.scopes):
            raise CanvasAuthFault(fault)
        if cancel is not None and type(cancel) is not threading.Event:
            raise CanvasAuthFault(fault)
        event = cancel if cancel is not None else threading.Event()
        with self._lock:
            self._expected(generation)
            credential = self._credential
            if (self._phase != 'connected' or credential is None
                    or user_id != credential.user_id or connection_id != self._connection
                    or self._read_event is not None or event.is_set() or self._now() >= credential.expires_at):
                raise CanvasAuthFault(fault)
            self._read_event = event

        def active():
            with self._lock:
                return (not self._closed and self._generation == generation
                        and self._connection == connection_id and self._phase == 'connected'
                        and self._credential is credential and self._read_event is event
                        and not event.is_set() and self._now() < credential.expires_at)

        def current(request_origin, operation, request_path):
            return (request_origin == origin and operation == read_operation
                    and request_path == path and active()
                    and admitted(origin, user_id, connection_id, generation, scope,
                                 path, purpose) is True and active())

        def access(request_origin):
            if not current(request_origin, read_operation, path):
                raise CanvasAuthFault(fault)
            return credential.access

        client = None
        result = None
        failed = False
        try:
            client = CanvasReadClient(origin, current, access, _transport=_transport)
            page = client.read(read_operation, course_id, assignment_id=assignment_id, cancel=event, **path_options)
            result = decode(page)
            if result is None or not current(origin, read_operation, path):
                failed = True
        except Exception:
            failed = True
        finally:
            try:
                if client is not None:
                    client.close()
                if not failed and not current(origin, read_operation, path):
                    failed = True
            except Exception:
                failed = True
            finally:
                with self._lock:
                    try:
                        failed = failed or not active()
                    finally:
                        self._read_event = None
        if failed:
            raise CanvasAuthFault(fault)
        result['acquisition'] = {
            'origin': origin, 'user_id': user_id, 'connection_id': connection_id,
            'generation': generation, 'request_path': path, 'purpose': purpose,
            'identity_evidence': 'provider token-response user ID',
        }
        return result

    def cleanup_status(self):
        """Owned transport observation only; not remote revocation/erasure proof."""
        with self._lock:
            value = self._owned_exchange.snapshot() if self._owned_exchange is not None else None
            return dict(profile='canvas-auth-cleanup-v1', closed=self._closed, transport=value)

    def disconnect(self, *, expected_generation):
        with self._lock:
            self._expected(expected_generation)
            self._cancel_active()
            self._generation += 1
            self._pending = self._credential = self._connection = None
            self._protected_refresh = None
            self._phase = 'disconnected'
            return self.snapshot()           # no provider revocation/deletion claim

    def close(self):
        with self._lock:
            self._cancel_active()
            self._generation += 1
            self._pending = self._credential = self._connection = None
            self._protected_refresh = None
            self._phase, self._closed = 'closed', True
        if self._owned_exchange is not None:
            self._owned_exchange.close()

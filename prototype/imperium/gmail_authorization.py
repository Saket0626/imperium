"""Service-owned Google desktop authorization for Gmail sending."""
import base64
from contextlib import closing
from dataclasses import dataclass
import hashlib
import hmac
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import secrets
from threading import Lock, Thread
from typing import Optional
import time
from urllib.parse import parse_qsl, urlencode, urlsplit

from .simulated_email import EmailSend, GmailProvider
from .source_contacts import _address

SEND_SCOPE = 'https://www.googleapis.com/auth/gmail.send'
EMAIL_SCOPE = 'https://www.googleapis.com/auth/userinfo.email'
SCOPES = ('openid', EMAIL_SCOPE, SEND_SCOPE)
ISSUER = 'https://accounts.google.com'
_CLIENT_ID = re.compile(r'[A-Za-z0-9_-]{1,180}\.apps\.googleusercontent\.com')
_TOKEN = re.compile(r'[A-Za-z0-9._~+/=-]{1,4096}')
_SUBJECT = re.compile(r'[A-Za-z0-9_-]{1,255}')


class GmailAuthorizationFault(ValueError):
    pass


class GmailReviewPreDispatchFault(GmailAuthorizationFault):
    """The current exact approval stopped before any provider submission."""


class GmailSavedReconnectRequired(GmailAuthorizationFault):
    """An exact saved record was previously consumed without a ready commit."""


def _unique(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError()
        values[key] = value
    return values


class _GoogleHttpUnauthorized(ValueError):
    pass


def _json_request(connect, host, method, path, *, body=None, headers=None, before_request=None):
    with closing(connect(host, timeout=5)) as connection:
        if before_request is not None:
            before_request()
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        if response.status == 401:
            raise _GoogleHttpUnauthorized()
        if (response.status != 200 or response.getheader('Content-Encoding') not in (None, 'identity')
                or (response.getheader('Content-Type') or '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise ValueError()
        raw = response.read(16385)
    if not 1 <= len(raw) <= 16384:
        raise ValueError()
    value = json.loads(raw, object_pairs_hook=_unique)
    if type(value) is not dict:
        raise ValueError()
    return value


@dataclass(frozen=True, repr=False)
class _Account:
    subject: str
    email: str
    access_token: str
    refresh_token: Optional[str]
    expires_at: float
    granted_scopes: frozenset = frozenset()


class GmailProtectedSender:
    """Exact-item service adapter. The native owner supplies a protected CAS backend.

    Neither an account label nor a successful OAuth exchange grants retention.
    A consumed record has no reusable credential until the exchange commits.
    """

    _profile = 'gmail-protected-sender-v1'

    @staticmethod
    def _binding_for(client_id, subject):
        if (type(client_id) is not str or not _CLIENT_ID.fullmatch(client_id)
                or type(subject) is not str or not _SUBJECT.fullmatch(subject)):
            raise GmailAuthorizationFault('gmail-protected-configuration')
        return ISSUER, client_id, SCOPES, subject

    @classmethod
    def item_locator(cls, client_id, subject):
        binding = cls._binding_for(client_id, subject)
        digest = hashlib.sha256(json.dumps(binding, separators=(',', ':')).encode('ascii')).hexdigest()
        return 'gmail-sender-v1:' + digest

    def __init__(self, client_id, subject, backend, admitted):
        if not callable(admitted):
            raise GmailAuthorizationFault('gmail-protected-configuration')
        self.binding = self._binding_for(client_id, subject)
        self.locator = self.item_locator(client_id, subject)
        self._backend = backend
        self._admitted = admitted

    def _require(self, operation):
        if self._admitted(self.binding, operation) is not True:
            raise ValueError()

    def _record(self, phase, account=None):
        value = dict(profile=self._profile, locator=self.locator,
                     revision=secrets.token_hex(16), phase=phase)
        if phase == 'ready':
            value.update(email=account.email, refresh=account.refresh_token)
        return json.dumps(value, separators=(',', ':'), sort_keys=True).encode('ascii')

    def _decode(self, raw):
        if type(raw) is not bytes or not 1 <= len(raw) <= 8192:
            raise ValueError()
        value = json.loads(raw.decode('ascii'), object_pairs_hook=_unique)
        fields = {'profile', 'locator', 'revision', 'phase'}
        if (type(value) is not dict or value.get('profile') != self._profile
                or value.get('locator') != self.locator or type(value.get('revision')) is not str
                or not re.fullmatch('[a-f0-9]{32}', value['revision'])):
            raise ValueError()
        if value.get('phase') == 'in-flight' and set(value) == fields:
            return None
        if (value.get('phase') != 'ready' or set(value) != fields | {'email', 'refresh'}
                or type(value['email']) is not str or not _address(value['email'])
                or type(value['refresh']) is not str or not _TOKEN.fullmatch(value['refresh'])):
            raise ValueError()
        return value['email'], value['refresh']

    def _replace(self, expected, replacement):
        if self._backend.compare_and_swap(self.locator, expected, replacement) is not True:
            raise ValueError()

    def _retain(self, account):
        self._require('retain-sender')
        if type(account) is not _Account or account.subject != self.binding[-1]:
            raise ValueError()
        self._replace(None, self._record('ready', account))

    def forget(self, expected_email=None):
        try:
            self._require('forget-sender')
            record = self._backend.read(self.locator)
            if record is not None:
                previous = self._decode(record)
                if previous is not None and expected_email is not None and previous[0] != expected_email:
                    raise ValueError()
                self._require('forget-sender')
                self._replace(record, None)
        except Exception:
            raise GmailAuthorizationFault('gmail-protected-forget-unavailable') from None

    def _begin_resume(self, expected_email):
        self._require('resume-sender')
        record = self._backend.read(self.locator)
        previous = self._decode(record)
        if previous is None:
            raise GmailSavedReconnectRequired('gmail-protected-reconnect-required')
        if expected_email is not None and previous[0] != expected_email:
            raise ValueError()
        marker = self._record('in-flight')
        self._require('resume-sender')
        self._replace(record, marker)
        return previous, marker

    def _finish_resume(self, marker, account):
        self._require('resume-sender')
        self._replace(marker, self._record('ready', account))


class _GoogleDesktopAuthorization:
    """One purpose-specific process-memory Google connection."""

    _retain_refresh = False
    _allow_expired_reconnect = False

    def __init__(self, client_id, *, client_secret=None, connect=HTTPSConnection, clock=time.monotonic):
        if (type(client_id) is not str or not _CLIENT_ID.fullmatch(client_id)
                or (client_secret is not None and (type(client_secret) is not str or
                    not re.fullmatch(r'[A-Za-z0-9_-]{1,256}', client_secret)))):
            raise GmailAuthorizationFault('gmail-publisher-configuration')
        self._client_id = client_id
        self._client_secret = client_secret
        self._connect = connect
        self._clock = clock
        self._lock = Lock()
        self._generation = 0
        self._pending = None
        self._exchanging = False
        self._account = None
        self._refreshing = None
        self._saved_sender = None
        self._consent_declined = False

    def begin(self, port, *, human_confirmed):
        if human_confirmed is not True or type(port) is not int or not 1024 <= port <= 65535:
            raise GmailAuthorizationFault('gmail-sign-in-unavailable')
        with self._lock:
            now = self._clock()
            account_blocks_sign_in = self._account and (
                not self._allow_expired_reconnect or now < self._account.expires_at)
            if account_blocks_sign_in or self._exchanging or (self._pending and now < self._pending[3]):
                raise GmailAuthorizationFault('gmail-sign-in-unavailable')
            redirect = f'http://127.0.0.1:{port}{self._callback_path}'
            state = secrets.token_urlsafe(32)
            verifier = secrets.token_urlsafe(48)
            self._generation += 1
            self._account = None
            self._consent_declined = False
            self._pending = redirect, state, verifier, now + 180
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).rstrip(b'=')
            parameters = dict(client_id=self._client_id, redirect_uri=redirect, response_type='code',
                scope=' '.join(self._scopes), state=state, code_challenge=challenge.decode('ascii'),
                code_challenge_method='S256', prompt='select_account consent')
            if self._retain_refresh:
                parameters['access_type'] = 'offline'
            return dict(generation=self._generation, authorization_url=ISSUER + '/o/oauth2/v2/auth?' + urlencode(parameters))

    def _accept_scopes(self, granted):
        return granted == frozenset(self._scopes)

    def _accept_subject(self, subject):
        return True

    def complete(self, callback, *, generation, source_current=None):
        try:
            if (type(callback) is not str or not callback.isascii() or not 1 <= len(callback) <= 8192
                    or any(ord(char) < 33 or ord(char) == 127 for char in callback) or '#' in callback):
                raise ValueError()
            parts = urlsplit(callback)
            if re.search(r'%(?![0-9A-Fa-f]{2})', parts.query):
                raise ValueError()
            query = _unique(parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True,
                                      errors='strict', max_num_fields=8))
            if (set(query) - {'code', 'state', 'scope', 'authuser', 'prompt', 'iss', 'error'}
                    or ('code' in query and 'error' in query)
                    or query.get('iss', ISSUER) != ISSUER
                    or not re.fullmatch(r'[A-Za-z0-9_-]{43}', query.get('state', ''))):
                raise ValueError()
        except (ValueError, UnicodeError):
            raise GmailAuthorizationFault('gmail-callback-unavailable') from None

        with self._lock:
            pending = self._pending
            now = self._clock()
            if (type(generation) is not int or generation != self._generation or not pending
                    or now >= pending[3] or parts._replace(query='').geturl() != pending[0]
                    or not hmac.compare_digest(query['state'], pending[1])):
                raise GmailAuthorizationFault('gmail-callback-unavailable')
            self._pending = None
            if source_current is not None and not source_current():
                raise GmailAuthorizationFault('gmail-consent-unavailable')
            code = query.get('code')
            if 'error' in query or not code or not _TOKEN.fullmatch(code):
                self._consent_declined = query.get('error') == 'access_denied' and 'code' not in query
                raise GmailAuthorizationFault('gmail-consent-unavailable')
            self._exchanging = True

        def require_current(expires_at=pending[3]):
            if source_current is not None and source_current() is not True:
                raise ValueError()
            with self._lock:
                if (generation != self._generation or not self._exchanging
                        or self._clock() >= expires_at):
                    raise ValueError()

        account = None
        try:
            form = dict(client_id=self._client_id, code=code, code_verifier=pending[2],
                        redirect_uri=pending[0], grant_type='authorization_code')
            if self._client_secret is not None:
                form['client_secret'] = self._client_secret
            response = _json_request(self._connect, 'oauth2.googleapis.com', 'POST', '/token',
                                     body=urlencode(form), headers={'Content-Type': 'application/x-www-form-urlencoded'},
                                     before_request=require_current)
            access = response.get('access_token')
            refresh = response.get('refresh_token') if self._retain_refresh else None
            expires = response.get('expires_in')
            scopes = response.get('scope')
            if (type(access) is not str or not _TOKEN.fullmatch(access)
                    or (self._retain_refresh and (type(refresh) is not str or not _TOKEN.fullmatch(refresh)))
                    or type(expires) is not int or not 1 <= expires <= 86400
                    or response.get('token_type') != 'Bearer'
                    or type(scopes) is not str or not self._accept_scopes(frozenset(scopes.split()))):
                raise ValueError()
            with self._lock:
                if (generation != self._generation or self._clock() >= min(now + expires, pending[3])
                        or (source_current is not None and not source_current())):
                    raise ValueError()
            identity = _json_request(self._connect, 'openidconnect.googleapis.com', 'GET', '/v1/userinfo',
                                     headers={'Authorization': 'Bearer ' + access},
                                     before_request=lambda: require_current(min(now + expires, pending[3])))
            subject = identity.get('sub')
            email = identity.get('email')
            if (type(subject) is not str or not _SUBJECT.fullmatch(subject)
                    or type(email) is not str or not _address(email)
                    or identity.get('email_verified') is not True or not self._accept_subject(subject)):
                raise ValueError()
            account = _Account(subject, email, access, refresh, now + expires, frozenset(scopes.split()))
        except Exception:
            pass

        with self._lock:
            if generation != self._generation:
                raise GmailAuthorizationFault('gmail-authorization-unavailable')
            self._exchanging = False
            if (account is None or self._clock() >= min(account.expires_at, pending[3])
                    or (source_current is not None and not source_current())):
                raise GmailAuthorizationFault('gmail-authorization-unavailable')
            self._account = account
            return self._status()

    def _status(self):
        account = self._account
        if account:
            phase = 'connected' if self._clock() < account.expires_at else 'expired'
        elif self._exchanging:
            phase = 'exchanging'
        elif self._pending and self._clock() < self._pending[3]:
            phase = 'awaiting-consent'
        else:
            phase = 'consent-declined' if self._consent_declined else 'disconnected'
        return dict(generation=self._generation, issuer=ISSUER,
                    subject=account.subject if account else None, email=account.email if account else None,
                    phase=phase)

    def status(self):
        with self._lock:
            return self._status()

    def disconnect(self):
        with self._lock:
            self._generation += 1
            self._pending = self._account = self._refreshing = None
            self._saved_sender = None
            self._exchanging = self._consent_declined = False

    def cancel(self, *, generation):
        with self._lock:
            if generation != self._generation or self._account is not None or not (self._pending or self._exchanging):
                return False
            self._generation += 1
            self._pending = None
            self._exchanging = False
            return True

    def _exchange_refresh(self, subject, email, refresh_token, started, current):
        def require_current():
            if current() is not True:
                raise ValueError()

        require_current()
        form = dict(client_id=self._client_id, refresh_token=refresh_token, grant_type='refresh_token')
        if self._client_secret is not None:
            form['client_secret'] = self._client_secret
        response = _json_request(self._connect, 'oauth2.googleapis.com', 'POST', '/token',
                                 body=urlencode(form), headers={'Content-Type': 'application/x-www-form-urlencoded'},
                                 before_request=require_current)
        access, expires = response.get('access_token'), response.get('expires_in')
        scopes = response.get('scope')
        refresh = response.get('refresh_token', refresh_token)
        if (type(access) is not str or not _TOKEN.fullmatch(access)
                or type(refresh) is not str or not _TOKEN.fullmatch(refresh)
                or type(expires) is not int or not 1 <= expires <= 86400
                or response.get('token_type') != 'Bearer'
                or type(scopes) is not str or len(scopes.split()) != len(self._scopes) or set(scopes.split()) != set(self._scopes)
                or current() is not True or self._clock() >= started + expires):
            raise ValueError()
        def current_identity():
            require_current()
            if self._clock() >= started + expires:
                raise ValueError()

        identity = _json_request(self._connect, 'openidconnect.googleapis.com', 'GET', '/v1/userinfo',
                                 headers={'Authorization': 'Bearer ' + access}, before_request=current_identity)
        if (identity.get('sub') != subject or identity.get('email') != email
                or identity.get('email_verified') is not True or current() is not True):
            raise ValueError()
        return _Account(subject, email, access, refresh, started + expires, frozenset(scopes.split()))

class _GmailSending:
    def send_status(self):
        """Report the current sender binding only when the session can send."""
        with self._lock:
            status = self._status()
            if status['phase'] == 'connected' and SEND_SCOPE not in self._account.granted_scopes:
                return dict(status, phase='send-not-granted')
            return status

    def sender(self, *, generation, subject, source_current=None):
        """Service-only sender acquisition. The send workflow owns message approval."""
        with self._lock:
            account = self._account
            if (type(generation) is not int or generation != self._generation or not account
                    or SEND_SCOPE not in account.granted_scopes or subject != account.subject
                    or self._clock() >= account.expires_at):
                raise GmailAuthorizationFault('gmail-sender-unavailable')
        def current():
            if source_current is not None and source_current() is not True:
                return False
            with self._lock:
                return (self._generation == generation and self._account is account
                        and self._clock() < account.expires_at)

        return GmailProvider(account.email, account.access_token, connect=self._connect, current=current)

class _GmailLabelReviews:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._read_slot = Lock()
        self._label_choice = None
        self._thread_choices = None
        self._followup_source = None

    def retire_label_choice(self, review=None):
        with self._lock:
            if review is None or (self._label_choice and self._label_choice[5] == review):
                self._label_choice = None

    def retire_thread_choices(self, review=None):
        with self._lock:
            if review is None or (self._thread_choices and self._thread_choices[2] == review):
                self._thread_choices = None
            if review is None or (self._followup_source and self._followup_source[2] == review):
                self._followup_source = None

    def followup_source_current(self, *, generation, thread_review, message_id, source_receipt):
        from .gmail_inbox import METADATA_SCOPE

        with self._lock:
            account, source = self._account, self._followup_source
            return (source is not None and account is not None
                    and generation == self._generation
                    and source[:5] == (account.subject, generation, thread_review, message_id, source_receipt)
                    and METADATA_SCOPE in account.granted_scopes
                    and self._clock() < min(source[5], account.expires_at))

    def disconnect(self):
        super().disconnect()
        self.retire_label_choice()
        self.retire_thread_choices()

    def _mail_read(self, generation, subject, admitted, purpose):
        from .gmail_inbox import _mail_read

        return _mail_read(self, generation, subject, admitted, purpose,
                          clear_label_choice=True)

    def list_label_choices(self, *, generation, subject, admitted, review):
        from .gmail_inbox import LABELS, LABEL_CHOICES, _user_labels, check_label_choices

        with self._mail_read(generation, subject, admitted, 'label-discovery') as (get, require_current, account):
            self.retire_label_choice()
            self.retire_thread_choices()
            labels, limited = _user_labels(get(LABELS + "?fields=labels(id,name,type)"))
            require_current()
            ticket = secrets.token_hex(16)
            view = dict(profile=LABEL_CHOICES, ticket=ticket, names=[name for _, name in labels], limited=limited)
            while len(json.dumps(view, ensure_ascii=True)) > 7000:
                view['names'].pop()
                view['limited'] = True
            labels = labels[:len(view['names'])]
            with self._lock:
                if account is not self._account or generation != self._generation:
                    raise ValueError('stale label choice')
                self._label_choice = (subject, generation, ticket, self._clock() + 180, labels, review)
            return check_label_choices(view)

    def read_inbox_sample(self, *, generation, subject, admitted, thread_review=None, thread_folder=None):
        from .gmail_inbox import SENT_SCOPE, _sample

        if thread_folder is not None and (thread_folder != 'sent' or thread_review is None):
            raise ValueError('mail sample unavailable')
        sent = thread_folder == 'sent'
        purpose = SENT_SCOPE if sent else 'inbox-header-preview'
        label = 'SENT' if sent else 'INBOX'
        with self._mail_read(generation, subject, admitted, purpose) as (get, require_current, account):
            self.retire_label_choice()
            self.retire_thread_choices()
            if thread_review is not None and (type(thread_review) is not str or not re.fullmatch('[a-f0-9]{32}', thread_review)):
                raise ValueError()
            sample = _sample(get, require_current, label)
            if thread_review is not None:
                rows = {row['message_id']: dict(row) for row in sample['rows']}
                with self._lock:
                    if account is not self._account or self._generation != generation:
                        raise ValueError()
                    self._thread_choices = (subject, generation, thread_review, self._clock() + 120, rows, label)
            return sample

    def read_thread_headers(self, *, generation, subject, admitted, thread_review, message_id):
        from .gmail_inbox import MESSAGE_ID, thread_header, thread_header_route, thread_headers

        with self._mail_read(generation, subject, admitted, 'selected-thread-headers') as (get, require_current, account):
            with self._lock:
                choices = self._thread_choices
                if (choices is None or choices[:3] != (subject, generation, thread_review)
                        or self._clock() >= choices[3] or type(message_id) is not str
                        or message_id not in choices[4]):
                    raise ValueError()
                anchor, anchor_label = choices[4][message_id], choices[5]
                visible_header = (anchor['internal_date'], anchor['from_header'], anchor['subject_header'])
                duplicates = sum(
                    (row['internal_date'], row['from_header'], row['subject_header']) == visible_header
                    for row in choices[4].values()
                )
                if duplicates != 1:
                    raise ValueError()
                self._thread_choices = None
            metadata = get(thread_header_route(message_id, anchor=True))
            thread = metadata.get('threadId') if type(metadata) is dict else None
            if (type(thread) is not str or not MESSAGE_ID.fullmatch(thread)
                    or thread_header(metadata, message_id, thread, label=anchor_label) != anchor):
                raise ValueError()
            result = thread_headers(get(thread_header_route(thread)), thread, anchor, anchor_label=anchor_label)
            require_current()
            if anchor_label == 'SENT' and any(row['message_id'] == message_id and row['mailbox_state'] == 'sent'
                                             for row in result['rows']):
                with self._lock:
                    if self._account is not account or self._generation != generation:
                        raise ValueError()
                    receipt = secrets.token_hex(16)
                    self._followup_source = (subject, generation, thread_review, message_id, receipt, choices[3])
                result['followup_source_receipt'] = receipt
            return result

    def read_label_sample(self, *, generation, subject, admitted, review, ticket, index):
        from .gmail_inbox import LABELS, _sample

        with self._mail_read(generation, subject, admitted, 'selected-label-header-preview') as (get, require_current, _):
            with self._lock:
                choice = self._label_choice
                if (choice is None or choice[0] != subject or choice[1] != generation
                        or choice[2] != ticket or choice[5] != review or self._clock() >= choice[3]):
                    raise ValueError('stale label choice')
                self._label_choice = None
                if type(index) is not int or not 0 <= index < len(choice[4]):
                    raise ValueError('label choice index')
                label, name = choice[4][index]
            def verify_label():
                detail = get(f'{LABELS}/{label}?fields=id,name,type')
                if detail != {'id':label, 'name':name, 'type':'user'}:
                    raise ValueError('label changed')
            verify_label()
            result = _sample(get, require_current, label, name)
            verify_label()
            require_current()
            return result


class GoogleWorkspaceAuthorization(_GmailSending, _GmailLabelReviews, _GoogleDesktopAuthorization):
    """A single consent session for explicitly selected, independently granted purposes."""

    _label = 'Google Workspace'
    _callback_path = '/workspace/oauth/callback'
    _allow_expired_reconnect = True

    @staticmethod
    def purpose_scopes():
        from .gmail_inbox import METADATA_SCOPE
        from .google_calendar import OWNED_EVENT_SCOPE

        return {'gmail-inbox': METADATA_SCOPE, 'gmail-send': SEND_SCOPE,
                'calendar-read': OWNED_EVENT_SCOPE}

    def __init__(self, client_id, *, purposes, expected_subject=None, **options):
        supported = self.purpose_scopes()
        if (type(purposes) is not tuple or not purposes
                or any(type(purpose) is not str or purpose not in supported for purpose in purposes)
                or len(set(purposes)) != len(purposes)
                or (expected_subject is not None and (
                    type(expected_subject) is not str or not _SUBJECT.fullmatch(expected_subject)))):
            raise GmailAuthorizationFault('google-workspace-configuration')
        self._purpose_scopes = {purpose: supported[purpose] for purpose in purposes}
        self._scopes = ('openid', EMAIL_SCOPE, *self._purpose_scopes.values())
        self._expected_subject = expected_subject
        super().__init__(client_id, **options)

    @property
    def requested_purposes(self):
        return tuple(self._purpose_scopes)

    def read_calendar(self, start, end, *, generation, subject, admitted, busy_only=False):
        from .google_calendar import _read_primary

        return _read_primary(self, start, end, generation=generation, subject=subject,
                             admitted=admitted, busy_only=busy_only)

    def _accept_scopes(self, granted):
        return ({'openid', EMAIL_SCOPE} < granted <= frozenset(self._scopes))

    def _accept_subject(self, subject):
        return self._expected_subject is None or subject == self._expected_subject

    def _status(self):
        status = super()._status()
        granted = self._account.granted_scopes if status['phase'] == 'connected' else ()
        return dict(status, granted_purposes=tuple(
            purpose for purpose, scope in self._purpose_scopes.items() if scope in granted))


class GmailAuthorization(_GmailSending, _GoogleDesktopAuthorization):
    """Google connection with Gmail send authority and optional local retention."""

    _scopes = SCOPES
    _callback_path = '/gmail/oauth/callback'
    _label = 'Gmail'
    _retain_refresh = True

    def _bound_storage(self, storage, subject):
        return (type(storage) is GmailProtectedSender and storage.binding ==
                (ISSUER, self._client_id, SCOPES, subject))

    def retain_sender(self, storage, *, generation, subject, expected_email=None):
        """Save only this already-verified sender under separate local admission."""
        try:
            with self._lock:
                account = self._account
                if (type(generation) is not int or self._generation != generation or account is None
                        or account.subject != subject or self._clock() >= account.expires_at
                        or (expected_email is not None and account.email != expected_email)
                        or self._refreshing is not None or not self._bound_storage(storage, subject)):
                    raise ValueError()
                storage._retain(account)
                self._saved_sender = storage.locator
        except Exception:
            raise GmailAuthorizationFault('gmail-protected-retain-unavailable') from None

    def forget_sender(self, storage, *, generation, subject, expected_email=None):
        """Remove the saved sign-in without revoking Google consent or sending."""
        with self._lock:
            if (type(generation) is not int or generation != self._generation
                    or not self._bound_storage(storage, subject)
                    or (self._account and self._account.subject != subject)):
                raise GmailAuthorizationFault('gmail-protected-forget-unavailable')
            storage.forget(expected_email)
            if self._saved_sender == storage.locator:
                self._saved_sender = None

    def resume_sender(self, storage, *, generation, subject, expected_email=None):
        """Resume into a fresh generation; no prior message review survives restart."""
        try:
            with self._lock:
                started = self._clock()
                if (type(generation) is not int or generation != self._generation
                        or not self._bound_storage(storage, subject)
                        or self._exchanging or self._refreshing is not None
                        or (self._pending and started < self._pending[3])
                        or (self._account and (self._saved_sender != storage.locator
                                              or started < self._account.expires_at))):
                    raise ValueError()
                (email, refresh), marker = storage._begin_resume(expected_email)
                self._pending = self._account = self._saved_sender = None
                self._generation += 1
                generation = self._generation
                self._exchanging = True
                self._consent_declined = False
        except GmailSavedReconnectRequired:
            raise
        except Exception:
            raise GmailAuthorizationFault('gmail-protected-resume-unavailable') from None

        def current():
            with self._lock:
                same = self._generation == generation and self._exchanging
            if same:
                storage._require('resume-sender')
            return same

        try:
            account = self._exchange_refresh(subject, email, refresh, started, current)
            with self._lock:
                if (self._generation != generation or not self._exchanging
                        or self._clock() >= account.expires_at):
                    raise ValueError()
                storage._finish_resume(marker, account)
                storage._require('resume-sender')
                self._account = account
                self._saved_sender = storage.locator
                self._exchanging = False
                return self._status()
        except Exception:
            with self._lock:
                if self._generation == generation:
                    self._exchanging = False
            raise GmailAuthorizationFault('gmail-protected-resume-unavailable') from None

    def refresh_for_review(self, *, generation, subject, current):
        """Refresh an expired in-memory sender before a new message review."""
        with self._lock:
            account = self._account
            if (type(generation) is not int or self._generation != generation or account is None
                    or account.subject != subject or self._refreshing is not None):
                raise GmailAuthorizationFault('gmail-authorization-unavailable')
            started = self._clock()
            if started < account.expires_at:
                return self._status()
            if self._saved_sender is not None:
                # In-memory renewal could rotate a refresh value still saved on disk.
                raise GmailAuthorizationFault('gmail-protected-resume-required')
            self._refreshing = account

        def same_connection():
            with self._lock:
                return self._generation == generation and self._account is account

        try:
            if not same_connection() or current() is not True:
                raise ValueError()
            replacement = self._exchange_refresh(account.subject, account.email, account.refresh_token,
                                                 started, lambda: same_connection() and current() is True)
            with self._lock:
                if (self._generation != generation or self._account is not account
                        or self._clock() >= replacement.expires_at):
                    raise ValueError()
                self._account = replacement
                return self._status()
        except Exception:
            pass
        finally:
            with self._lock:
                if self._refreshing is account:
                    self._refreshing = None
        raise GmailAuthorizationFault('gmail-authorization-unavailable')


def _review_text(value, limit, *, multiline=False):
    if type(value) is not str or not value.strip() or len(value.encode('utf-8')) > limit:
        raise ValueError()
    for char in value:
        if (ord(char) < 32 or 127 <= ord(char) <= 159) and not (multiline and char in '\n\t'):
            raise ValueError()
        if char in '\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069':
            raise ValueError()


class GmailReviewedSend:
    """One local review at a time, using the current sender and native source binding."""

    def __init__(self, authorization, journal_path, *, clock=time.monotonic):
        self._authorization = authorization
        self._journal_path = journal_path
        self._clock = clock
        self._lock = Lock()
        self._pending = None
        self._review_id = None
        self._retired_sender_review = None
        self._superseded_review = None
        self._generation = 0

    @staticmethod
    def _fingerprint(account, message):
        return hashlib.sha256(json.dumps(
            (account['issuer'], account['subject'], account['email'], message), ensure_ascii=True
        ).encode('ascii')).hexdigest()

    def _activity_scope(self, account):
        identity = GmailProtectedSender._binding_for(self._authorization._client_id, account['subject'])
        return hashlib.sha256(json.dumps((identity, account['email']), ensure_ascii=True).encode('ascii')).hexdigest()

    def sender_activity(self):
        account = self._authorization.send_status()
        if account['phase'] != 'connected':
            raise GmailAuthorizationFault('gmail-activity-unavailable')
        result = EmailSend(self._journal_path, None).sender_activity(self._activity_scope(account))
        if self._authorization.send_status() != account:
            raise GmailAuthorizationFault('gmail-activity-unavailable')
        return result

    def recorded_outcome(self, *, recipient, subject, body, source_current):
        """Check local evidence for the exact draft and currently admitted sender."""
        try:
            if type(recipient) is not str or not _address(recipient):
                raise ValueError()
            _review_text(subject, 120)
            _review_text(body, 512, multiline=True)
            account = self._authorization.send_status()
            if account['phase'] != 'connected' or source_current() is not True:
                raise ValueError()
            fingerprint = self._fingerprint(account, (recipient, subject, body))
            result = EmailSend(self._journal_path, None).recorded_outcome(fingerprint)
            if source_current() is not True or self._authorization.send_status() != account:
                raise ValueError()
            return result
        except Exception:
            raise GmailAuthorizationFault('gmail-outcome-unavailable') from None

    def prepare(self, *, recipient, subject, body, source_current, on_outcome=None):
        """Trusted caller supplies the recipient from the active native source review."""
        with self._lock:
            if self._pending is not None:
                self._superseded_review = self._review_digest(self._pending[0])
            self._pending = None
            self._review_id = None
            self._generation += 1
            generation = self._generation

        def current():
            if source_current() is not True:
                return False
            with self._lock:
                return generation == self._generation

        try:
            if type(recipient) is not str or not _address(recipient) or current() is not True:
                raise ValueError()
            _review_text(subject, 120)
            _review_text(body, 512, multiline=True)
            account = self._authorization.send_status()
            if account['phase'] == 'expired' and isinstance(self._authorization, GmailAuthorization):
                account = self._authorization.refresh_for_review(
                    generation=account['generation'], subject=account['subject'], current=current)
            if account['phase'] != 'connected' or current() is not True:
                raise ValueError()
            review = dict(review_id=secrets.token_hex(16), sender=account['email'],
                          recipient=recipient, subject=subject, body=body)
            with self._lock:
                if generation != self._generation or self._authorization.send_status() != account:
                    raise ValueError()
                self._pending = (review, account, source_current, self._clock() + 180, on_outcome)
                self._review_id = review['review_id']
            return dict(review)
        except Exception:
            pass
        raise GmailAuthorizationFault('gmail-review-unavailable')

    def cancel(self, *, sender_changed=False, review_id=None):
        with self._lock:
            if review_id is not None and review_id != self._review_id:
                return
            if sender_changed and self._pending is not None:
                self._retired_sender_review = self._review_digest(self._pending[0])
            self._pending = None
            self._review_id = None
            self._generation += 1

    @staticmethod
    def _review_digest(review):
        return hashlib.sha256(json.dumps(review, sort_keys=True, ensure_ascii=True).encode("ascii")).digest()

    def submit(self, reviewed, *, human_confirmed):
        try:
            confirmed = human_confirmed is True and type(reviewed) is dict
            with self._lock:
                if confirmed and self._review_digest(reviewed) in (
                        self._retired_sender_review, self._superseded_review):
                    raise GmailReviewPreDispatchFault('gmail-review-no-longer-current')
                pending = self._pending
                if (pending is None or type(reviewed) is not dict
                        or reviewed.get('review_id') != pending[0]['review_id']):
                    raise ValueError()
                self._pending = None
                generation = self._generation
            if not confirmed or reviewed != pending[0]:
                raise ValueError()
            review, account, source_current, deadline, on_outcome = pending
            if (self._clock() >= deadline or source_current() is not True
                    or self._authorization.send_status() != account):
                raise GmailReviewPreDispatchFault('gmail-review-no-longer-current')

            def current():
                if source_current() is not True:
                    return False
                with self._lock:
                    return generation == self._generation and self._clock() < deadline

            provider = self._authorization.sender(generation=account['generation'],
                subject=account['subject'], source_current=current)
            if not current():
                raise GmailReviewPreDispatchFault('gmail-review-no-longer-current')
            message = (review['recipient'], review['subject'], review['body'])
            fingerprint = self._fingerprint(account, message)
        except GmailReviewPreDispatchFault:
            raise
        except Exception:
            pass
        else:
            result = EmailSend(self._journal_path, provider)._submit_message(
                fingerprint, message, report_previous_acceptance=True, sender_scope=self._activity_scope(account))
            if result.status == 'gmail-not-submitted':
                raise GmailReviewPreDispatchFault('gmail-review-no-longer-current')
            if on_outcome is not None:
                try:
                    on_outcome(result.status)
                except Exception:
                    pass
            return result
        raise GmailAuthorizationFault('gmail-review-unavailable')


class _CallbackServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *args):
        self._request_slot = Lock()
        super().__init__(*args)

    def process_request(self, request, client_address):
        # The browser can read a response before its worker finishes closing the socket.
        # Allow that cleanup to finish without starting a second callback worker.
        if not self._request_slot.acquire(timeout=0.2):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._request_slot.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._request_slot.release()

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(2)
        return connection, address

    def handle_error(self, request, client_address):
        # The callback contains a one-use authorization code.
        pass


class _CallbackHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        server = self.server
        origin = f'http://127.0.0.1:{server.server_port}'
        status = 400
        if (self.headers.get_all('Host') == [f'127.0.0.1:{server.server_port}']
                and self.path.startswith(server.authorization._callback_path + '?')):
            try:
                server.authorization.complete(origin + self.path, generation=server.generation,
                                              source_current=server.source_current)
            except GmailAuthorizationFault:
                pass
            else:
                status = 200
        self._respond(status)

    def send_error(self, code, message=None, explain=None):
        self._respond(code)

    def _respond(self, code):
        outcome = 'completed' if code == 200 else 'did not complete'
        body = f'{self.server.authorization._label} authorization {outcome}. Return to VANCE.'.encode('ascii')
        self.send_response(code)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        self.wfile.write(body)


class _GoogleLoopback:
    """Own the exact local callback socket for one approved sign-in."""

    def __init__(self, authorization, *, human_confirmed, source_current=None):
        if human_confirmed is not True or type(authorization) is not self._authorization_type:
            raise GmailAuthorizationFault('gmail-sign-in-unavailable')
        server = _CallbackServer(('127.0.0.1', 0), _CallbackHandler)
        try:
            self.request = authorization.begin(server.server_port, human_confirmed=True)
        except BaseException:
            server.server_close()
            raise
        server.authorization = authorization
        server.generation = self.request['generation']
        server.source_current = source_current
        self._server = server
        self._thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.1}, daemon=True)
        try:
            self._thread.start()
        except BaseException:
            authorization.cancel(generation=server.generation)
            server.server_close()
            raise

    def close(self):
        server = self._server
        if server is None:
            return
        self._server = None
        server.authorization.cancel(generation=server.generation)
        try:
            server.shutdown()
        finally:
            server.server_close()
        self._thread.join()


class GmailLoopback(_GoogleLoopback):
    _authorization_type = GmailAuthorization


class GoogleWorkspaceLoopback(_GoogleLoopback):
    _authorization_type = GoogleWorkspaceAuthorization

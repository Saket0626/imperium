"""Build the reviewed Discord user-app install URL for a publisher application."""
import json
import re
import secrets
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock
import time
from urllib.parse import parse_qsl, urlencode, urlsplit


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate Discord field')
        result[key] = value
    return result


def _snowflake(value):
    return (type(value) is str and re.fullmatch('[1-9][0-9]{16,19}', value) is not None
            and int(value) < 2**64)


def user_install_url(application_id):
    """Request command installation for the user's account."""
    if not _snowflake(application_id):
        raise ValueError('Discord publisher application ID')
    return 'https://discord.com/oauth2/authorize?' + urlencode({
        'client_id': application_id,
        'integration_type': '1',
        'scope': 'applications.commands',
    })


def review_discord_publisher(value, application_id):
    """Validate the public publisher settings embedded in a release."""
    if (type(value) is not dict or set(value) not in ({'origin', 'callback_path'}, {'origin', 'callback_path', 'signed_installation'})
            or ('signed_installation' in value and value['signed_installation'] is not True)
            or not _snowflake(application_id) or type(value['origin']) is not str
            or type(value['callback_path']) is not str):
        raise ValueError('Discord publisher configuration')
    origin, path = value['origin'], value['callback_path']
    if (not re.fullmatch(r'https://[a-z0-9.-]+(?::[0-9]{1,5})?', origin)
            or not re.fullmatch(r'/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+', path)
            or path in ('/discord/setup/begin', '/discord/setup/receipt', '/discord/setup/cancel')):
        raise ValueError('Discord publisher destination')
    parsed = urlsplit(origin)
    if parsed.port == 0 or not parsed.hostname:
        raise ValueError('Discord publisher destination')
    return dict(value)


def ed25519_verifier(public_key, *, openssl):
    """Bind verification to the publisher key and an absolute OpenSSL 3 path."""
    executable = Path(openssl)
    if (not executable.is_absolute() or type(public_key) is not str
            or not re.fullmatch('[0-9a-fA-F]{64}', public_key)):
        raise ValueError('Discord signature configuration')
    # RFC 8410 SubjectPublicKeyInfo for the 32-byte Ed25519 public key.
    public_der = bytes.fromhex('302a300506032b6570032100' + public_key)

    def verify(message, signature):
        if (type(message) is not bytes or not 1 <= len(message) <= 16396
                or type(signature) is not bytes or len(signature) != 64):
            return False
        try:
            with TemporaryDirectory(prefix='imperium-discord-') as directory:
                root = Path(directory)
                key, data, signed = (root / name for name in ('key.der', 'message', 'signature'))
                key.write_bytes(public_der)
                data.write_bytes(message)
                signed.write_bytes(signature)
                result = subprocess.run(
                    [str(executable), 'pkeyutl', '-verify', '-pubin', '-keyform', 'DER',
                     '-inkey', str(key), '-rawin', '-in', str(data), '-sigfile', str(signed)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, env={}, timeout=3, check=False)
                return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    return verify


def verified_user_installation(body, *, timestamp, signature, application_id, expected_user_id,
                               command_id, verify_signature, now, setup_code=None):
    """Check one signed Discord command as evidence of a user installation.

    The receiver supplies a verifier bound to the configured application's public
    key. A positive result describes this interaction, with no durable grant.
    """
    if (type(body) is not bytes or not 1 <= len(body) <= 16384
            or type(timestamp) is not str or not re.fullmatch('[0-9]{1,12}', timestamp)
            or abs(now - int(timestamp)) > 60
            or type(signature) is not str or not re.fullmatch('[0-9a-fA-F]{128}', signature)):
        return False
    for identity in (application_id, expected_user_id, command_id):
        if not _snowflake(identity):
            return False

    try:
        if verify_signature(timestamp.encode('ascii') + body, bytes.fromhex(signature)) is not True:
            return False
        payload = json.loads(body.decode('utf-8'), object_pairs_hook=_unique_fields)
        if (type(payload) is not dict or payload.get('application_id') != application_id
                or type(payload.get('type')) is not int or payload['type'] != 2):
            return False
        command = payload.get('data')
        owners = payload.get('authorizing_integration_owners')
        if type(command) is not dict or command.get('id') != command_id or type(owners) is not dict:
            return False
        if setup_code is not None:
            options = command.get('options')
            if (options != [{'name': 'setup_code', 'type': 3, 'value': setup_code}]
                    or type(options[0]['type']) is not int):
                return False
        if 'member' in payload:
            member = payload['member']
            if type(member) is not dict or 'user' in payload:
                return False
            actor = member.get('user')
        else:
            actor = payload.get('user')
        return (type(actor) is dict and actor.get('id') == expected_user_id
                and owners.get('1') == expected_user_id)
    except (ValueError, TypeError, RecursionError):
        return False

def discord_interaction_receiver(session, application_id):
    """A bounded WSGI receiver for a configured one-use installation challenge."""
    if type(session) is not DiscordInstallSession or not session.matches_application(application_id):
        raise ValueError('Discord interaction session')

    def receive(environ, start_response):
        status, payload = '400 Bad Request', {}
        if environ.get('REQUEST_METHOD') != 'POST':
            status = '405 Method Not Allowed'
        elif not environ.get('QUERY_STRING') and not environ.get('HTTP_TRANSFER_ENCODING'):
            try:
                length = environ.get('CONTENT_LENGTH')
                if type(length) is not str or not re.fullmatch('[1-9][0-9]{0,4}', length):
                    raise ValueError()
                size = int(length)
                if size > 16384:
                    raise ValueError()
                body = environ['wsgi.input'].read(size)
                if type(body) is not bytes or len(body) != size:
                    raise ValueError()
                status, payload = session.respond(
                    body, timestamp=environ.get('HTTP_X_SIGNATURE_TIMESTAMP'),
                    signature=environ.get('HTTP_X_SIGNATURE_ED25519'),
                )
            except (KeyError, OSError, ValueError):
                pass
        raw = json.dumps(payload, separators=(',', ':')).encode('ascii')
        start_response(status, [('Content-Type', 'application/json'),
                                ('Content-Length', str(len(raw))), ('Cache-Control', 'no-store')])
        return [raw]

    return receive


class DiscordInstallSession:
    """One in-memory setup attempt for an explicitly selected Discord account."""

    def __init__(self, *, application_id, command_id, public_key, openssl, clock=time.time):
        if not _snowflake(application_id) or not _snowflake(command_id):
            raise ValueError('Discord setup application or command')
        self._application_id = application_id
        self._command_id = command_id
        self._verify_signature = ed25519_verifier(public_key, openssl=openssl)
        self._clock = clock
        self._lock = Lock()
        self._pending = None
        self._verified = None

    def begin(self, expected_user_id, *, replace=True):
        if not _snowflake(expected_user_id):
            raise ValueError('Discord setup account')
        attempt = (secrets.token_urlsafe(18), expected_user_id, self._clock() + 300, secrets.token_urlsafe(32))
        with self._lock:
            current = self._pending or self._verified
            if not replace and current is not None and self._clock() < current[2]:
                return None
            self._pending = attempt
            self._verified = None
        return {'setup_code': attempt[0], 'install_url': user_install_url(self._application_id),
                'receipt': attempt[3]}

    def cancel(self):
        with self._lock:
            self._pending = None
            self._verified = None

    def cancel_receipt(self, receipt):
        if not _setup_token(receipt):
            return False
        with self._lock:
            attempt = self._pending or self._verified
            if (attempt is None or self._clock() >= attempt[2]
                    or not secrets.compare_digest(receipt, attempt[3])):
                return False
            self._pending = None
            self._verified = None
            return True

    def redeem(self, receipt, *, report_pending=False):
        if not _setup_token(receipt):
            return None
        with self._lock:
            attempt = self._verified
            if attempt is None:
                pending = self._pending
                if (report_pending and pending is not None and self._clock() < pending[2]
                        and secrets.compare_digest(receipt, pending[3])):
                    return {'phase': 'pending'}
                return None
            _, user, expires, expected = attempt
            if self._clock() >= expires:
                self._verified = None
                return None
            if not secrets.compare_digest(receipt, expected):
                return None
            self._verified = None
            return {'phase': 'installation-verified', 'application_id': self._application_id, 'user_id': user}

    def matches_application(self, application_id):
        return application_id == self._application_id

    def respond(self, body, *, timestamp, signature):
        """Acknowledge Discord PING or consume one current signed command."""
        if (type(body) is not bytes or not 1 <= len(body) <= 16384
                or type(timestamp) is not str or not re.fullmatch('[0-9]{1,12}', timestamp)
                or abs(self._clock() - int(timestamp)) > 60
                or type(signature) is not str or not re.fullmatch('[0-9a-fA-F]{128}', signature)
                or self._verify_signature(timestamp.encode('ascii') + body, bytes.fromhex(signature)) is not True):
            return '401 Unauthorized', {}
        try:
            payload = json.loads(body.decode('utf-8'), object_pairs_hook=_unique_fields)
        except (ValueError, RecursionError):
            return '400 Bad Request', {}
        if (type(payload) is not dict or payload.get('application_id') != self._application_id
                or type(payload.get('type')) is not int):
            return '400 Bad Request', {}
        if payload['type'] == 1:
            return '200 OK', {'type': 1}
        if self.confirm(body, timestamp=timestamp, signature=signature):
            return '200 OK', {'type': 4, 'data': {'content': 'Discord installation verified.', 'flags': 64}}
        return '400 Bad Request', {}

    def confirm(self, body, *, timestamp, signature):
        with self._lock:
            attempt = self._pending
        if attempt is None:
            return False
        code, user, expires, _ = attempt
        now = self._clock()
        if now >= expires or not verified_user_installation(
                body, timestamp=timestamp, signature=signature, application_id=self._application_id,
                expected_user_id=user, command_id=self._command_id, verify_signature=self._verify_signature,
                now=now, setup_code=code):
            return False
        with self._lock:
            if self._pending is not attempt or self._clock() >= expires:
                return False
            self._pending = None
            self._verified = attempt
            return True


class DiscordOAuthConnection:
    """Publisher-side Discord OAuth attempt with a fixed HTTPS callback."""

    _scopes = frozenset(('identify', 'applications.commands'))

    def __init__(self, application_id, redirect_uri, *, exchange, authorization_info, clock=time.monotonic):
        redirect = urlsplit(redirect_uri)
        if (not _snowflake(application_id) or redirect.scheme != 'https' or not redirect.hostname
                or redirect.username is not None or redirect.password is not None
                or not redirect.path or redirect.query or redirect.fragment
                or not callable(exchange) or not callable(authorization_info)):
            raise ValueError('Discord OAuth publisher configuration')
        self._application_id = application_id
        self._redirect_uri = redirect_uri
        self._exchange = exchange
        self._authorization_info = authorization_info
        self._clock = clock
        self._lock = Lock()
        self._attempt = None
        self._receipt = None

    def begin(self):
        return self._begin(None)

    def begin_setup(self):
        """Return the browser URL and a separate desktop-only receipt capability."""
        receipt = secrets.token_urlsafe(32)
        return {'authorization_url': self._begin(receipt), 'receipt': receipt}

    def _begin(self, receipt):
        state = secrets.token_urlsafe(32)
        with self._lock:
            expires = self._clock() + 300
            self._attempt = (state, expires, False)
            self._receipt = (receipt, expires, None) if receipt is not None else None
        return 'https://discord.com/oauth2/authorize?' + urlencode({
            'client_id': self._application_id, 'redirect_uri': self._redirect_uri,
            'response_type': 'code', 'scope': 'identify applications.commands',
            'integration_type': '1', 'prompt': 'consent', 'state': state,
        })

    def cancel(self):
        with self._lock:
            self._attempt = None
            self._receipt = None

    def take_setup_receipt(self, receipt, *, report_pending=False):
        if type(receipt) is not str or not re.fullmatch('[A-Za-z0-9_-]{43}', receipt):
            return None
        with self._lock:
            entry = self._receipt
            if entry is None:
                return None
            if self._clock() >= entry[1]:
                self._receipt = None
                return None
            if not secrets.compare_digest(entry[0], receipt):
                return None
            if entry[2] is None:
                return {'phase': 'pending'} if report_pending else None
            self._receipt = None
            return entry[2]

    def take_installation_challenge(self, receipt, session):
        """Exchange a completed OAuth receipt for a challenge of its verified user."""
        if not _setup_token(receipt) or not session.matches_application(self._application_id):
            return None
        with self._lock:
            entry = self._receipt
            if (entry is None or self._clock() >= entry[1]
                    or not secrets.compare_digest(entry[0], receipt)):
                return None
            evidence = entry[2]
            if evidence is None:
                return {'phase': 'pending'}
            if evidence in ({'phase': 'declined'}, {'phase': 'failed'}):
                self._receipt = None
                return evidence
            user = evidence.get('user_id')
            if not _snowflake(user) or evidence.get('application_id') != self._application_id:
                return None
            challenge = session.begin(user, replace=False)
            if challenge is None:
                return {'phase': 'pending'}
            self._receipt = None
            return dict(challenge, application_id=self._application_id, user_id=user)

    def decline(self, query):
        if (set(query) not in ({'state', 'iss', 'error'}, {'state', 'iss', 'error', 'error_description'})
                or query['iss'] != 'https://discord.com' or query['error'] != 'access_denied'
                or not _setup_token(query['state'])):
            raise ValueError('Discord authorization callback refused')
        with self._lock:
            attempt = self._attempt
            if (attempt is None or attempt[2] or self._clock() >= attempt[1]
                    or not secrets.compare_digest(attempt[0], query['state'])):
                raise ValueError('Discord authorization callback refused')
            self._attempt = None
            if self._receipt is not None:
                self._receipt = (*self._receipt[:2], {'phase': 'declined'})

    def complete(self, query):
        """Return account-bound OAuth evidence from Discord's authorization API."""
        if (type(query) is not dict or set(query) != {'state', 'iss', 'code'}
                or query['iss'] != 'https://discord.com'
                or type(query['state']) is not str or not re.fullmatch('[A-Za-z0-9_-]{43}', query['state'])
                or type(query['code']) is not str or not re.fullmatch('[A-Za-z0-9_-]{1,256}', query['code'])):
            raise ValueError('Discord authorization callback refused')
        with self._lock:
            attempt = self._attempt
            if (attempt is None or attempt[2] or self._clock() >= attempt[1]
                    or not secrets.compare_digest(attempt[0], query['state'])):
                raise ValueError('Discord authorization callback refused')
            claimed = (attempt[0], attempt[1], True)
            self._attempt = claimed
        evidence = None
        try:
            token = self._exchange(query['code'], self._redirect_uri)
            if (type(token) is not dict or type(token.get('token_type')) is not str
                    or token['token_type'].lower() != 'bearer'
                    or type(token.get('scope')) is not str or set(token['scope'].split()) != self._scopes
                    or type(token.get('access_token')) is not str
                    or not re.fullmatch('[A-Za-z0-9._~-]{1,512}', token['access_token'])):
                raise ValueError()
            info = self._authorization_info(token['access_token'])
            if (info['application']['id'] != self._application_id or type(info['scopes']) is not list
                    or set(info['scopes']) != self._scopes or not _snowflake(info['user']['id'])):
                raise ValueError()
            evidence = {'application_id': self._application_id, 'user_id': info['user']['id']}
        except Exception:
            raise ValueError('Discord authorization could not be verified') from None
        finally:
            with self._lock:
                current = self._attempt is claimed and self._clock() < claimed[1]
                if self._attempt is claimed:
                    self._attempt = None
                    if current and self._receipt is not None:
                        outcome = {'phase': 'failed'} if evidence is None else dict(evidence)
                        self._receipt = (*self._receipt[:2], outcome)
                    else:
                        self._receipt = None
        if not current:
            raise ValueError('Discord authorization attempt is no longer current')
        return evidence


    def receipt_handler(self):
        """Redeem a desktop receipt using a POST bearer header behind publisher HTTPS."""
        def handle(environ, start_response):
            path = environ.get('PATH_INFO')
            if environ.get('REQUEST_METHOD') != 'POST' or path != '/discord/setup/receipt':
                status, evidence = '404 Not Found', None
            elif (environ.get('QUERY_STRING') or environ.get('CONTENT_LENGTH') not in ('', '0', None)
                  or environ.get('HTTP_TRANSFER_ENCODING')):
                status, evidence = '400 Bad Request', None
            else:
                header = environ.get('HTTP_AUTHORIZATION', '')
                receipt = header.removeprefix('Bearer ')
                evidence = self.take_setup_receipt(receipt, report_pending=True) if header.startswith('Bearer ') else None
                if evidence == {'phase': 'pending'}:
                    status = '202 Accepted'
                elif evidence is not None:
                    status = '200 OK'
                else:
                    status, evidence = '404 Not Found', {'phase': 'receipt-unavailable'}
            body = json.dumps(evidence, separators=(',', ':')).encode('ascii')
            start_response(status, [
                ('Content-Type', 'application/json'),
                ('Content-Length', str(len(body))),
                ('Cache-Control', 'no-store'),
                ('Referrer-Policy', 'no-referrer'),
                ('X-Content-Type-Options', 'nosniff'),
            ])
            return [body]

        return handle

    def callback_handler(self, record_authorization):
        """Build a WSGI callback for this setup session behind publisher HTTPS."""
        if not callable(record_authorization):
            raise ValueError('Discord authorization receiver')
        path = urlsplit(self._redirect_uri).path

        def handle(environ, start_response):
            if environ.get('REQUEST_METHOD') != 'GET' or environ.get('PATH_INFO') != path:
                status, body = '404 Not Found', b'Not found.'
            else:
                try:
                    raw = environ.get('QUERY_STRING', '')
                    if len(raw) > 2048:
                        raise ValueError()
                    pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True,
                                      errors='strict', max_num_fields=4)
                    query = _unique_fields(pairs)
                    if 'error' in query:
                        self.decline(query)
                        status, body = '200 OK', b'Discord authorization declined. Return to VANCE.'
                    else:
                        record_authorization(self.complete(query))
                        status, body = '200 OK', b'Discord authorization verified. Return to VANCE.'
                except ValueError:
                    status, body = '400 Bad Request', b'Discord authorization could not be verified.'
            start_response(status, [
                ('Content-Type', 'text/plain; charset=utf-8'),
                ('Content-Length', str(len(body))),
                ('Cache-Control', 'no-store'),
                ('Referrer-Policy', 'no-referrer'),
                ('X-Content-Type-Options', 'nosniff'),
            ])
            return [body]

        return handle


def discord_publisher_connection(application_id, redirect_uri, *, client_secret,
                                 connect=None, clock=time.monotonic):
    """Construct the publisher OAuth flow with fixed Discord API destinations."""
    from base64 import b64encode
    from contextlib import closing
    from http.client import HTTPSConnection

    if (not _snowflake(application_id) or type(client_secret) is not str
            or not re.fullmatch('[A-Za-z0-9_-]{1,256}', client_secret)):
        raise ValueError('Discord publisher credential configuration')
    connect = HTTPSConnection if connect is None else connect
    basic = b64encode(f'{application_id}:{client_secret}'.encode('ascii')).decode('ascii')

    def request(method, path, headers, body=None):
        with closing(connect('discord.com', timeout=5)) as connection:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            if (response.status != 200
                    or response.getheader('Content-Encoding') not in (None, 'identity')
                    or (response.getheader('Content-Type') or '').split(';', 1)[0].strip() != 'application/json'):
                raise ValueError('Discord authorization response refused')
            raw = response.read(16385)
        if not 1 <= len(raw) <= 16384:
            raise ValueError('Discord authorization response size')
        return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_fields)

    def exchange(code, callback):
        body = urlencode(dict(grant_type='authorization_code', code=code, redirect_uri=callback))
        return request('POST', '/api/v10/oauth2/token', {
            'Authorization': 'Basic ' + basic, 'Content-Type': 'application/x-www-form-urlencoded',
        }, body)

    def authorization_info(token):
        return request('GET', '/api/v10/oauth2/@me', {'Authorization': 'Bearer ' + token})

    return DiscordOAuthConnection(application_id, redirect_uri, exchange=exchange,
                                  authorization_info=authorization_info, clock=clock)


def _publisher_post(publisher_origin, path, *, expected_status, connect, receipt=None, alternate_statuses=()):
    from contextlib import closing
    from http.client import HTTPSConnection, HTTPException

    origin = urlsplit(publisher_origin)
    if (origin.scheme != 'https' or not origin.hostname or origin.username is not None
            or origin.password is not None or origin.path or origin.query or origin.fragment):
        raise ValueError('Discord publisher origin')
    connect = HTTPSConnection if connect is None else connect
    headers = {'Authorization': 'Bearer ' + receipt} if receipt is not None else {}
    try:
        with closing(connect(origin.hostname, origin.port or 443, timeout=5)) as connection:
            connection.request('POST', path, headers=headers)
            response = connection.getresponse()
            if path in ('/discord/setup/cancel', '/discord/install/cancel') and response.status == 404:
                return None
            status = response.status
            if (status not in (expected_status, *alternate_statuses) or response.getheader('Content-Type') != 'application/json'
                    or response.getheader('Content-Encoding') not in (None, 'identity')):
                raise ValueError()
            limit = 1024 if receipt is not None else 4096
            raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError()
        result = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_fields)
        if type(result) is not dict:
            raise ValueError()
        alternate_results = {
                202: ({'phase': 'pending'},), 404: ({'phase': 'receipt-unavailable'},),
                409: ({'phase': 'declined'}, {'phase': 'failed'}),
        }
        if ((status in alternate_statuses and result not in alternate_results[status])
                or (status == expected_status and any(result in alternate_results[code] for code in alternate_statuses))):
            raise ValueError()
        return result
    except (OSError, HTTPException, ValueError, RecursionError):
        raise ValueError('Discord publisher response could not be verified') from None


def _setup_token(value):
    return type(value) is str and re.fullmatch('[A-Za-z0-9_-]{43}', value) is not None


def begin_publisher_setup(publisher_origin, application_id, *, callback_path, connect=None):
    """Start OAuth at the pinned publisher and verify the exact browser destination."""
    if (not _snowflake(application_id) or type(callback_path) is not str
            or not re.fullmatch(r'/[A-Za-z0-9_/-]+', callback_path)):
        raise ValueError('Discord setup configuration')
    result = _publisher_post(publisher_origin, '/discord/setup/begin', expected_status=201, connect=connect)
    if (set(result) != {'authorization_url', 'receipt'} or not _setup_token(result['receipt'])
            or type(result['authorization_url']) is not str):
        raise ValueError('Discord setup response')
    url = urlsplit(result['authorization_url'])
    if (url.scheme, url.netloc, url.path, url.fragment) != ('https', 'discord.com', '/oauth2/authorize', ''):
        raise ValueError('Discord authorization destination')
    query = _unique_fields(parse_qsl(url.query, strict_parsing=True, max_num_fields=7))
    state = query.pop('state', None)
    if (not _setup_token(state) or state == result['receipt']
            or query != {'client_id': application_id, 'redirect_uri': publisher_origin + callback_path,
                         'response_type': 'code', 'scope': 'identify applications.commands',
                         'integration_type': '1', 'prompt': 'consent'}
            or result['receipt'] in result['authorization_url']):
        raise ValueError('Discord authorization request')
    return result


def retrieve_setup_receipt(publisher_origin, application_id, receipt, *, connect=None):
    """Retrieve an OAuth result from the configured publisher's HTTPS origin."""
    if not _snowflake(application_id) or not _setup_token(receipt):
        raise ValueError('Discord receipt configuration')
    evidence = _publisher_post(publisher_origin, '/discord/setup/receipt',
                               expected_status=200, connect=connect, receipt=receipt,
                               alternate_statuses=(202, 404))
    if evidence == {'phase': 'pending'}:
        return None
    if evidence in ({'phase': 'declined'}, {'phase': 'failed'}, {'phase': 'receipt-unavailable'}):
        return evidence
    if evidence is not None and (set(evidence) != {'application_id', 'user_id'}
                                 or evidence['application_id'] != application_id
                                 or not _snowflake(evidence['user_id'])):
        raise ValueError('Discord receipt could not be verified')
    return evidence


def begin_installation_challenge(publisher_origin, application_id, receipt, *, connect=None):
    """Exchange a private OAuth attempt receipt for the signed-command challenge."""
    if not _snowflake(application_id) or not _setup_token(receipt):
        raise ValueError('Discord installation challenge configuration')
    result = _publisher_post(publisher_origin, '/discord/install/begin',
                             expected_status=201, connect=connect, receipt=receipt,
                             alternate_statuses=(202, 404, 409))
    if result in ({'phase': 'pending'}, {'phase': 'receipt-unavailable'}, {'phase': 'declined'}, {'phase': 'failed'}):
        return result
    if (set(result) != {'setup_code', 'receipt', 'install_url', 'application_id', 'user_id'}
            or result['application_id'] != application_id or not _snowflake(result['user_id'])
            or result['install_url'] != user_install_url(application_id)
            or not _setup_token(result['receipt']) or result['receipt'] == receipt
            or type(result['setup_code']) is not str
            or not re.fullmatch('[A-Za-z0-9_-]{24}', result['setup_code'])):
        raise ValueError('Discord installation challenge could not be verified')
    return result


def retrieve_installation_receipt(publisher_origin, application_id, expected_user_id, receipt, *, connect=None):
    """Read installation evidence for the account already reviewed by the desktop."""
    if not (_snowflake(application_id) and _snowflake(expected_user_id) and _setup_token(receipt)):
        raise ValueError('Discord installation receipt configuration')
    evidence = _publisher_post(publisher_origin, '/discord/install/receipt',
                               expected_status=200, connect=connect, receipt=receipt,
                               alternate_statuses=(202, 404))
    if evidence == {'phase': 'pending'}:
        return None
    if evidence == {'phase': 'receipt-unavailable'}:
        return evidence
    if evidence != {'phase': 'installation-verified', 'application_id': application_id,
                    'user_id': expected_user_id}:
        raise ValueError('Discord installation receipt could not be verified')
    return evidence


def cancel_publisher_setup(publisher_origin, receipt, *, connect=None):
    """Retire an OAuth attempt at its publisher using the desktop receipt."""
    if not _setup_token(receipt):
        raise ValueError('Discord receipt configuration')
    result = _publisher_post(publisher_origin, '/discord/setup/cancel',
                             expected_status=200, connect=connect, receipt=receipt)
    return result == {'phase': 'canceled'}


def cancel_installation_challenge(publisher_origin, receipt, *, connect=None):
    if not _setup_token(receipt):
        raise ValueError('Discord installation receipt configuration')
    return _publisher_post(publisher_origin, '/discord/install/cancel', expected_status=200,
                           connect=connect, receipt=receipt) == {'phase': 'canceled'}


class DiscordSetupPublisher:
    """Route independent desktop attempts behind a publisher HTTPS service."""

    def __init__(self, make_connection, callback_path, *, clock=time.monotonic, interaction_session=None):
        if (not callable(make_connection) or not callback_path.startswith('/')
                or callback_path in ('/discord/setup/begin', '/discord/setup/receipt', '/discord/setup/cancel')):
            raise ValueError('Discord setup publisher configuration')
        self._make_connection = make_connection
        self._callback_path = callback_path
        self._clock = clock
        self._lock = Lock()
        self._attempts = {}
        self._interaction_session = interaction_session

    def __call__(self, environ, start_response):
        method, path = environ.get('REQUEST_METHOD'), environ.get('PATH_INFO')
        raw = environ.get('QUERY_STRING', '')
        handler = None
        redeeming = None
        status, result = '404 Not Found', None
        with self._lock:
            now = self._clock()
            self._attempts = {receipt: attempt for receipt, attempt in self._attempts.items()
                              if attempt[0] > now}
            if method == 'POST' and path == '/discord/setup/begin':
                if (raw or environ.get('CONTENT_LENGTH') not in ('', '0', None)
                        or environ.get('HTTP_TRANSFER_ENCODING')):
                    status = '400 Bad Request'
                elif len(self._attempts) >= 128:
                    status = '503 Service Unavailable'
                else:
                    connection = self._make_connection()
                    result = connection.begin_setup()
                    state = dict(parse_qsl(urlsplit(result['authorization_url']).query))['state']
                    self._attempts[result['receipt']] = (now + 300, state, connection)
                    status = '201 Created'
            elif method == 'GET' and path == self._callback_path and len(raw) <= 2048:
                try:
                    query = _unique_fields(parse_qsl(raw, strict_parsing=True, max_num_fields=4))
                except ValueError:
                    query = {}
                for _, state, connection in self._attempts.values():
                    if state == query.get('state'):
                        handler = connection.callback_handler(lambda _: None)
                        break
            elif method == 'POST' and path == '/discord/setup/cancel':
                if (raw or environ.get('CONTENT_LENGTH') not in ('', '0', None)
                        or environ.get('HTTP_TRANSFER_ENCODING')):
                    status = '400 Bad Request'
                else:
                    header = environ.get('HTTP_AUTHORIZATION', '')
                    receipt = header.removeprefix('Bearer ') if header.startswith('Bearer ') else ''
                    attempt = self._attempts.pop(receipt, None) if _setup_token(receipt) else None
                    if attempt is not None:
                        attempt[2].cancel()
                        status, result = '200 OK', {'phase': 'canceled'}
            elif (method == 'POST' and path == '/discord/install/begin'
                  and self._interaction_session is not None):
                if (raw or environ.get('CONTENT_LENGTH') not in ('', '0', None)
                        or environ.get('HTTP_TRANSFER_ENCODING')):
                    status = '400 Bad Request'
                else:
                    header = environ.get('HTTP_AUTHORIZATION', '')
                    receipt = header.removeprefix('Bearer ')
                    attempt = self._attempts.get(receipt) if header.startswith('Bearer ') and _setup_token(receipt) else None
                    result = attempt[2].take_installation_challenge(receipt, self._interaction_session) if attempt else None
                    if result is None:
                        result = {'phase': 'receipt-unavailable'}
                    elif result == {'phase': 'pending'}:
                        status = '202 Accepted'
                    else:
                        status = '409 Conflict' if result.get('phase') in ('declined', 'failed') else '201 Created'
                        del self._attempts[receipt]
            elif method == 'POST' and path == '/discord/setup/receipt':
                header = environ.get('HTTP_AUTHORIZATION', '')
                attempt = self._attempts.get(header.removeprefix('Bearer ')) if header.startswith('Bearer ') else None
                if attempt is not None:
                    handler = attempt[2].receipt_handler()
                    redeeming = (header.removeprefix('Bearer '), attempt)
                elif not (raw or environ.get('CONTENT_LENGTH') not in ('', '0', None)
                          or environ.get('HTTP_TRANSFER_ENCODING')):
                    result = {'phase': 'receipt-unavailable'}
        if handler is not None:
            if redeeming is None:
                return handler(environ, start_response)

            def redeemed(status, headers):
                if status == '200 OK':
                    receipt, attempt = redeeming
                    with self._lock:
                        if self._attempts.get(receipt) is attempt:
                            del self._attempts[receipt]
                return start_response(status, headers)

            return handler(environ, redeemed)
        body = json.dumps(result, separators=(',', ':')).encode('ascii')
        start_response(status, [('Content-Type', 'application/json'),
                                ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'),
                                ('Referrer-Policy', 'no-referrer')])
        return [body]

"""Explicit, bounded Canvas GET transport; not connected to application accounts.

No sign-in, token discovery/storage/refresh, cookie reuse, redirects, pagination
following, writes, retries or automatic startup. Caller supplies an origin-bound
current-consent predicate (origin, operation, exact path) and credential provider
after real account setup. The predicate must bind the same account/consent epoch;
a generic active flag alone cannot establish that boundary.
Callback flags are not OS identity or containment. Cancellation discards output;
it cannot recall a dispatched HTTPS request or guarantee socket interruption.
Default I/O runs in an owned child with parent-controlled pipe deadlines and
kill/reap on expiry/cancel. This is not an OS sandbox or hard real-time bound:
process creation/termination and scheduling can exceed the eligibility window.
"""
from dataclasses import dataclass
from datetime import timedelta
import http.client
import math
import re
import ssl
import threading
import time
import unicodedata
from urllib.parse import parse_qsl, quote, urlsplit

from .canvas_assignment import _identity, _Invalid
from .planning_time import TimeFault, parse_date, parse_instant, resolve_local

CAP = 65536
_TOKEN = re.compile(r'[A-Za-z0-9._~+/\-]+=*\Z')
_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\Z')
_EVENT = type(threading.Event())
_OPERATIONS = frozenset({'courses', 'course', 'course-assignments', 'course-syllabus', 'student-enrollments', 'teacher-enrollments', 'teacher-users', 'assignment', 'course-calendar', 'course-file-metadata'})


class CanvasReadFault(ValueError):
    pass


@dataclass(frozen=True)
class CanvasReadPage:
    origin: str
    operation: str
    request_path: str
    content: bytes
    coverage: str = 'one bounded response; pagination and account coverage unresolved'
    authority: str = 'transport response only; caller must bind account, grant and source freshness'
    next_page: str = None


def _origin(value):
    good = False
    if type(value) is str and 1 <= len(value) <= 261 and value.isascii():
        if not any(ord(c) <= 32 or ord(c) == 127 for c in value):
            try:
                parsed = urlsplit(value)
            except ValueError:
                raise CanvasReadFault('canvas-origin') from None
            host = parsed.hostname or ''
            labels = host.split('.')
            good = (value == 'https://' + host and len(host) <= 253
                    and len(labels) >= 2 and all(_LABEL.fullmatch(x) for x in labels)
                    and 2 <= len(labels[-1]) <= 63 and labels[-1].isalpha())
    if not good:
        raise CanvasReadFault('canvas-origin')
    return value


def _calendar_path(course_id, start, end):
    """Canonical worker route for a civil day or bounded UTC day interval."""
    try:
        identity = _identity(course_id)[0]
        if len(start) == 10:
            if parse_date(start).isoformat() != start or end != start:
                raise ValueError()
        else:
            if any(not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z', x)
                   for x in (start, end)):
                raise ValueError()
            duration = parse_instant(end, None) - parse_instant(start, None)
            if not timedelta(hours=23, seconds=-1) <= duration <= timedelta(hours=25, seconds=-1):
                raise ValueError()
    except (TypeError, ValueError, _Invalid):
        raise CanvasReadFault('canvas-calendar-day') from None
    return (f'/api/v1/calendar_events?type=event&context_codes%5B%5D=course_{identity}'
            f'&start_date={start}&end_date={end}&excludes%5B%5D=description'
            '&excludes%5B%5D=child_events&excludes%5B%5D=assignment&per_page=50')


def _assignment_page_key(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,96}', value) is not None


def _assignment_search_text(value):
    if type(value) is not str or value != value.strip():
        return False
    try:
        categories = (unicodedata.category(char) for char in value)
        return (2 <= len(value.encode('utf-8')) <= 48
                and all(not category.startswith('C') and category not in ('Zl', 'Zp')
                        for category in categories))
    except UnicodeError:
        return False


def _assignment_query(value):
    if '#' in value or re.search(r'%(?![A-Fa-f0-9]{2})', value):
        return None
    for field in value.split('&'):
        name, _, raw = field.partition('=')
        if name not in {'per_page', 'page', 'search_term'}:
            return None
        if name == 'page' and not _assignment_page_key(raw):
            return None
    try:
        pairs = parse_qsl(value, keep_blank_values=True, strict_parsing=True,
                          errors='strict', max_num_fields=3)
    except (UnicodeError, ValueError):
        return None
    args = dict(pairs)
    if len(args) != len(pairs):
        return None
    if (args.get('per_page') != '10'
            or ('search_term' in args and not _assignment_search_text(args['search_term']))):
        return None
    return args


def _assignment_request(path):
    match = re.fullmatch(r'/api/v1/courses/([1-9][0-9]{0,18})/assignments\?([^#]+)', path)
    if match is None:
        return None
    args = _assignment_query(match[2])
    if args is None:
        return None
    if path != _path('course-assignments', match[1], assignment_page=args.get('page'),
                     assignment_search=args.get('search_term')):
        return None
    return args


def _assignment_next_page(origin, path, header):
    """Accept only an unambiguous next link for the exact admitted collection."""
    if type(header) is not str or not 1 <= len(header) <= 4096:
        return None
    current = _assignment_request(path)
    if current is None:
        return None
    if not header.isascii() or any(ord(c) < 32 or ord(c) == 127 for c in header):
        return None
    links = [re.fullmatch(r' *<([^<> ]+)> *; *rel="(current|next|prev|first|last)" *', item)
             for item in header.split(',')]
    if any(link is None for link in links):
        return None
    next_links = [link[1] for link in links if link[2] == 'next']
    if len(next_links) != 1:
        return None
    prefix = origin + path.partition('?')[0] + '?'
    if not next_links[0].startswith(prefix):
        return None
    args = _assignment_query(next_links[0][len(prefix):])
    if args is None or args.get('search_term') != current.get('search_term'):
        return None
    key = args.get('page')
    return key if key not in (None, '1', current.get('page')) else None


def _path(operation, course_id, assignment_id=None, *, user_id=None, calendar_day=None, course_time_zone=None,
          file_id=None, assignment_page=None, assignment_search=None):
    if type(operation) is not str or operation not in _OPERATIONS:
        raise CanvasReadFault('canvas-operation')
    if assignment_page is not None and (operation != 'course-assignments' or not _assignment_page_key(assignment_page)):
        raise CanvasReadFault('canvas-assignment-page')
    if assignment_search is not None and (operation != 'course-assignments' or not _assignment_search_text(assignment_search)):
        raise CanvasReadFault('canvas-assignment-search')
    if operation != 'student-enrollments' and user_id is not None:
        raise CanvasReadFault('canvas-user-id')
    if operation != 'course-file-metadata' and file_id is not None:
        raise CanvasReadFault('canvas-file-id')
    if operation != 'assignment' and assignment_id is not None:
        raise CanvasReadFault('canvas-assignment-id')
    if operation != 'course-calendar' and (calendar_day is not None or course_time_zone is not None):
        raise CanvasReadFault('canvas-calendar-day')
    if operation == 'courses':
        if course_id is not None:
            raise CanvasReadFault('canvas-course-id')
        return '/api/v1/courses?enrollment_type=student&per_page=100'
    failed, identity = False, None
    try:
        identity = _identity(course_id)[0]
    except _Invalid:
        failed = True
    if failed:
        raise CanvasReadFault('canvas-course-id')
    if operation == 'course-calendar':
        try:
            day = parse_date(calendar_day)
            if course_time_zone is None:
                return _calendar_path(identity, calendar_day, calendar_day)
            from .canvas_instructors import canvas_course_time_zone
            if canvas_course_time_zone(course_time_zone) is None:
                raise TimeFault('zone')
            start = resolve_local(calendar_day, '00:00:00', course_time_zone)
            stop = resolve_local((day + timedelta(days=1)).isoformat(), '00:00:00', course_time_zone)
            end = stop - timedelta(seconds=1)
        except (TimeFault, OverflowError):
            raise CanvasReadFault('canvas-calendar-day') from None
        return _calendar_path(identity, start.isoformat().replace('+00:00', 'Z'),
                              end.isoformat().replace('+00:00', 'Z'))
    base = '/api/v1/courses/' + identity
    if operation == 'course-file-metadata':
        try:
            file = _identity(file_id)[0]
        except _Invalid:
            raise CanvasReadFault('canvas-file-id') from None
        return base + '/files/' + file
    if operation == 'assignment':
        try:
            assignment = _identity(assignment_id)[0]
        except _Invalid:
            raise CanvasReadFault('canvas-assignment-id') from None
        return base + '/assignments/' + assignment
    if operation == 'course':
        return base
    if operation == 'course-assignments':
        path = base + '/assignments?per_page=10'
        if assignment_search is not None:
            path += '&search_term=' + quote(assignment_search, safe='')
        return path if assignment_page is None else path + '&page=' + assignment_page
    if operation == 'course-syllabus':
        return base + '?include%5B%5D=syllabus_body'
    if operation == 'student-enrollments':
        try:
            user = _identity(user_id)[0]
        except _Invalid:
            raise CanvasReadFault('canvas-user-id') from None
        return base + '/enrollments?type%5B%5D=StudentEnrollment&state%5B%5D=active&user_id=' + user + '&per_page=100'
    if operation == 'teacher-enrollments':
        return base + '/enrollments?type%5B%5D=TeacherEnrollment&per_page=100'
    return base + '/users?enrollment_type%5B%5D=teacher&per_page=100'


def _verified_tls_context():
    # create_default_context can open SSLKEYLOGFILE from the environment on
    # supported Python/OpenSSL builds. Build the verified client context without
    # that optional logging hook; do not change/read ambient logging settings.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    for name in ('VERIFY_X509_PARTIAL_CHAIN', 'VERIFY_X509_STRICT'):
        context.verify_flags |= getattr(ssl, name, 0)
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    if ssl.HAS_ALPN:
        context.set_alpn_protocols(['http/1.1'])
    return context


def _https_get(origin, path, token, timeout):
    # HTTPSConnection performs no redirect following and has no cookie jar or
    # ambient proxy lookup. Never weaken default certificate/hostname checks.
    connection = http.client.HTTPSConnection(urlsplit(origin).hostname, port=443,
        timeout=timeout, context=_verified_tls_context())
    try:
        connection.request('GET', path, headers={'Authorization': 'Bearer ' + token,
            'Accept': 'application/json', 'Accept-Encoding': 'identity'})
        response = connection.getresponse()
        body = response.read(CAP + 1) if response.status == 200 else b''
        result = (response.status, response.getheader('Content-Type'),
                  response.getheader('Content-Encoding'), body)
        page = _assignment_next_page(origin, path, response.getheader('Link')) if response.status == 200 else None
        return result + (page,) if page is not None else result
    finally:
        connection.close()


class CanvasReadClient:
    def __init__(self, origin, current, credential, *, _transport=None,
                 _clock=time.monotonic):
        self._origin = _origin(origin)
        if (not all(callable(x) for x in (current, credential, _clock))
                or (_transport is not None and not callable(_transport))):
            raise CanvasReadFault('canvas-configuration')
        self._owned_transport = None
        if _transport is None:
            from .canvas_read_process import CanvasProcessTransport
            self._owned_transport = CanvasProcessTransport()
        self._current, self._credential = current, credential
        self._transport, self._clock = _transport, _clock
        self._lock, self._active, self._closed = threading.Lock(), None, False
        self._last_clock = None

    @property
    def origin(self):
        return self._origin

    def close(self):
        with self._lock:
            self._closed = True
            if self._active is not None:
                self._active.set()
        if self._owned_transport is not None:
            self._owned_transport.close()

    def _now(self):
        value = self._clock()
        if type(value) not in (int, float) or not math.isfinite(value):
            raise CanvasReadFault('canvas-clock')
        with self._lock:
            if self._last_clock is not None and value < self._last_clock:
                raise CanvasReadFault('canvas-clock')
            self._last_clock = value
        return value

    def _checkpoint(self, event, operation, path, deadline):
        with self._lock:
            if self._closed or self._active is not event or event.is_set():
                raise CanvasReadFault('canvas-cancelled')
        allowed = self._current(self.origin, operation, path)
        now = self._now()
        # External callbacks run outside the lock and can close/cancel this turn.
        with self._lock:
            if self._closed or self._active is not event or event.is_set():
                raise CanvasReadFault('canvas-cancelled')
            if allowed is not True:
                raise CanvasReadFault('canvas-consent')
            if now >= deadline:
                raise CanvasReadFault('canvas-deadline')
        return deadline - now

    def read(self, operation, course_id=None, *, cancel, assignment_id=None, user_id=None,
             calendar_day=None, course_time_zone=None, file_id=None, assignment_page=None,
             assignment_search=None):
        if type(cancel) is not _EVENT:
            raise CanvasReadFault('canvas-cancel-event')
        path = _path(operation, course_id, assignment_id, user_id=user_id, calendar_day=calendar_day,
                     course_time_zone=course_time_zone, file_id=file_id, assignment_page=assignment_page,
                     assignment_search=assignment_search)
        with self._lock:
            if self._closed or cancel.is_set():
                raise CanvasReadFault('canvas-cancelled')
            if self._active is not None:
                raise CanvasReadFault('canvas-busy')
            self._active = cancel
            self._last_clock = None
        failed, result = False, None
        try:
            deadline = self._now() + 5.0
            self._checkpoint(cancel, operation, path, deadline)
            token = self._credential(self.origin)
            if (type(token) is not str or not 1 <= len(token) <= 4096
                    or not _TOKEN.fullmatch(token)):
                raise CanvasReadFault('canvas-credential')
            remaining = self._checkpoint(cancel, operation, path, deadline)
            if self._owned_transport is None:
                response = self._transport(self.origin, path, token, remaining)
            else:
                response = self._owned_transport.read(self.origin, path, token, remaining, cancel=cancel)
            self._checkpoint(cancel, operation, path, deadline)
            if type(response) is not tuple or len(response) not in (4, 5):
                raise CanvasReadFault('canvas-response')
            status, content_type, encoding, body = response[:4]
            next_page = response[4] if len(response) == 5 else None
            if len(response) == 5 and (operation != 'course-assignments' or not _assignment_page_key(next_page)):
                raise CanvasReadFault('canvas-response')
            if type(status) is not int or status != 200:
                raise CanvasReadFault('canvas-response')
            if (type(content_type) is not str or len(content_type) > 256
                    or content_type.split(';')[0].strip().lower() != 'application/json'
                    or (encoding is not None and (type(encoding) is not str or encoding != 'identity'))
                    or type(body) is not bytes or not 1 <= len(body) <= CAP):
                raise CanvasReadFault('canvas-response')
            result = CanvasReadPage(self.origin, operation, path, body, next_page=next_page)
            self._checkpoint(cancel, operation, path, deadline)
        except Exception:
            failed = True
        finally:
            with self._lock:
                if self._closed or self._active is not cancel or cancel.is_set():
                    failed = True
                if self._active is cancel:
                    self._active = None
        # Provider, TLS, callback, HTTP and token errors never escape as chains,
        # diagnostics or response bodies. No automatic reauth/retry/fallback.
        if failed:
            raise CanvasReadFault('canvas-read-unavailable')
        return result

"""Purpose-specific Google Calendar authorization and one bounded primary window."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import sqlite3
import threading
import time
import unicodedata
from urllib.parse import urlencode

from .broker import (CALENDAR_RETAINED_REVIEW_KEY, CALENDAR_RETENTION_SECONDS,
                     Broker, Busy, Rejected, database, digest)
from .planning_time import _zone, parse_date, resolve_local


from .gmail_authorization import (EMAIL_SCOPE, ISSUER, GoogleWorkspaceAuthorization, _GoogleDesktopAuthorization, _GoogleHttpUnauthorized,
                                  _GoogleLoopback, _json_request)


OWNED_EVENT_SCOPE = 'https://www.googleapis.com/auth/calendar.events.owned.readonly'
EVENT_FIELDS = ('kind,timeZone,nextPageToken,items(id,status,summary,transparency,eventType,endTimeUnspecified,'
                'start(date,dateTime,timeZone),end(date,dateTime,timeZone))')
BUSY_EVENT_FIELDS = EVENT_FIELDS.replace('status,summary,', 'status,')
_TYPES = ('default', 'focusTime', 'outOfOffice')
_TIMESTAMP = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}'
                        r'(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})')
_EVENT_ID = re.compile(r'[A-Za-z0-9_-]{1,1024}')
_LOCAL_TIME = re.compile(r'([0-9]{4}-[0-9]{2}-[0-9]{2})T([0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,6}))?')


def _instant(value):
    if type(value) is not str or not _TIMESTAMP.fullmatch(value) or value.endswith('-00:00'):
        raise ValueError('calendar timestamp')
    if not value.endswith('Z') and (int(value[-5:-3]) > 23 or int(value[-2:]) > 59):
        raise ValueError('calendar offset')
    if value.endswith('Z'):
        value = value[:-1] + '+00:00'
    # Python 3.9 accepts only three or six fractional digits.
    if value[19] == '.':
        value = value[:20] + value[20:-6].ljust(6, '0') + value[-6:]
    return datetime.fromisoformat(value)


def _window(start, end):
    low, high = _instant(start), _instant(end)
    if any(value.microsecond or value.utcoffset() != timedelta() for value in (low, high)):
        raise ValueError('whole-second UTC window required')
    if not timedelta() < high-low <= timedelta(days=7):
        raise ValueError('calendar window')
    return low, high


def primary_events_route(start, end, *, busy_only=False):
    low, high = _window(start, end)
    utc = lambda instant: instant.isoformat().replace('+00:00', 'Z')
    return '/calendar/v3/calendars/primary/events?' + urlencode(dict(
        timeMin=utc(low), timeMax=utc(high), singleEvents='true', orderBy='startTime',
        showDeleted='false', showHiddenInvitations='false', maxResults=50, fields=BUSY_EVENT_FIELDS if busy_only else EVENT_FIELDS,
        eventTypes=_TYPES), doseq=True)


def _event_instant(part):
    if set(part) not in ({'dateTime'}, {'dateTime', 'timeZone'}):
        raise ValueError()
    text, zone = part['dateTime'], part.get('timeZone')
    if type(text) is not str:
        raise ValueError()
    if 'timeZone' in part:
        if type(zone) is not str or len(zone) > 80:
            raise ValueError()
        zone_info = _zone(zone)
    else:
        zone_info = None
    if _TIMESTAMP.fullmatch(text):
        instant = _instant(text)
        if zone_info is not None and instant.astimezone(zone_info).utcoffset() != instant.utcoffset():
            raise ValueError()
        return instant
    match = _LOCAL_TIME.fullmatch(text)
    if not match or zone_info is None:
        raise ValueError()
    day, wall, fraction = match.groups()
    return resolve_local(day, wall, zone) + timedelta(microseconds=int((fraction or '0').ljust(6, '0')))


def primary_event_candidates(payload, start, end, *, busy_only=False):
    low, high = _window(start, end)
    if type(payload) is not dict or payload.get('kind') != 'calendar#events':
        raise ValueError('calendar response shape')
    zone = payload.get('timeZone')
    if type(zone) is not str or len(zone) > 80:
        raise ValueError('calendar zone')
    _zone(zone)
    rows = payload.get('items')
    if type(rows) is not list or len(rows) > 50:
        raise ValueError('calendar page')
    token = payload.get('nextPageToken')
    if 'nextPageToken' in payload and (type(token) is not str or not 1 <= len(token) <= 2048):
        raise ValueError('calendar page token')
    identifiers = Counter(row['id'] for row in rows if type(row) is dict
                          and type(row.get('id')) is str and _EVENT_ID.fullmatch(row['id']))
    out = []
    for row in rows:
        try:
            if (type(row) is not dict or type(row.get('id')) is not str or identifiers[row['id']] != 1
                    or row.get('status', 'confirmed') not in ('confirmed', 'tentative')
                    or row.get('eventType', 'default') not in _TYPES
                    or row.get('transparency', 'opaque') not in ('opaque', 'transparent')
                    or row.get('endTimeUnspecified', False) is not False):
                raise ValueError()
            left, right = row.get('start'), row.get('end')
            if type(left) is not dict or type(right) is not dict:
                raise ValueError()
            if 'dateTime' in left and 'dateTime' in right:
                begin, finish = _event_instant(left), _event_instant(right)
                timing = dict(kind='instant', start=begin.isoformat(), end=finish.isoformat())
            elif set(left) == set(right) == {'date'}:
                begin_day, finish_day = parse_date(left['date']), parse_date(right['date'])
                begin = resolve_local(begin_day.isoformat(), '00:00:00', zone)
                finish = resolve_local(finish_day.isoformat(), '00:00:00', zone)
                timing = dict(kind='all-day', start=begin_day.isoformat(), end_exclusive=finish_day.isoformat(),
                              zone=zone, start_instant=begin.isoformat(), end_instant=finish.isoformat())
            else:
                raise ValueError()
            if not (begin < finish and begin < high and finish > low):
                raise ValueError()
            title = None if busy_only else row.get('summary')
            if title is not None and (type(title) is not str or not 1 <= len(title.encode('utf-8')) <= 256
                    or not title.strip() or any(unicodedata.category(ch).startswith('C') for ch in title)):
                raise ValueError()
            candidate = dict(event_id=row['id'], status=row.get('status', 'confirmed'), title=title, timing=timing,
                             blocks_time=row.get('transparency', 'opaque') == 'opaque')
            out.append((begin.astimezone(timezone.utc), candidate))
        except (TypeError, ValueError, OverflowError):
            continue
    out.sort(key=lambda row: (row[0], row[1]['event_id']))
    return dict(calendar='primary', calendar_zone=zone, requested_event_types=list(_TYPES),
                candidates=[candidate for _, candidate in out],
                omitted_count=len(rows)-len(out), page_complete=token is None,
                usable_complete=token is None and len(rows)==len(out), covers_other_calendars=False)


class GoogleCalendarFault(ValueError):
    pass


class GoogleCalendarAuthorization(_GoogleDesktopAuthorization):
    _scopes = ('openid', EMAIL_SCOPE, OWNED_EVENT_SCOPE)
    _callback_path = '/calendar/oauth/callback'
    _allow_expired_reconnect = True
    _label = 'Google Calendar'

    def read_primary(self, start, end, *, generation, subject, admitted, busy_only=False):
        return _read_primary(self, start, end, generation=generation, subject=subject,
                             admitted=admitted, busy_only=busy_only)


def _read_primary(authorization, start, end, *, generation, subject, admitted, busy_only=False):
    """Fetch one explicitly admitted window for the current verified principal."""
    def current():
        with authorization._lock:
            return (authorization._generation == generation and authorization._account is account
                    and authorization._clock() < account.expires_at)

    try:
        route = primary_events_route(start, end, busy_only=busy_only)
        with authorization._lock:
            account = authorization._account
            if (type(generation) is not int or generation != authorization._generation or account is None
                    or OWNED_EVENT_SCOPE not in account.granted_scopes
                    or subject != account.subject or authorization._clock() >= account.expires_at):
                raise ValueError()
        def require_current():
            if admitted(generation, subject, start, end) is not True or not current():
                raise ValueError()

        require_current()
        try:
            payload = _json_request(authorization._connect, 'www.googleapis.com', 'GET', route,
                                    headers={'Authorization': 'Bearer ' + account.access_token},
                                    before_request=require_current)
        except _GoogleHttpUnauthorized:
            with authorization._lock:
                if authorization._generation == generation and authorization._account is account:
                    authorization._generation += 1
                    authorization._account = None
            raise
        result = primary_event_candidates(payload, start, end, busy_only=busy_only)
        require_current()
        return result
    except Exception:
        raise GoogleCalendarFault('google-calendar-read-unavailable') from None


@dataclass(frozen=True)
class _CalendarRefreshGrant:
    generation: int
    subject: str
    horizon: int
    cadence: int
    deadline: float


def availability_plan_windows(plan):
    if type(plan) is not dict or set(plan) != {'start', 'end', 'blocks'}:
        raise ValueError()
    low, high = _window(plan['start'], plan['end'])
    if type(plan['blocks']) is not list or len(plan['blocks']) > 64:
        raise ValueError()
    windows = []
    for block in plan['blocks']:
        if type(block) is not dict or set(block) != {'start', 'end'}:
            raise ValueError()
        left, right = _window(block['start'], block['end'])
        if left >= high or right <= low:
            raise ValueError()
        windows.append((max(low, left), min(high, right)))
    return low, high, windows


class CalendarAvailabilityRefresh:
    """Session-only availability refresh for one expressly admitted primary calendar."""

    def __init__(self, authorization, *, clock=time.monotonic):
        self._authorization = authorization
        self._clock = clock
        self._lock = threading.Lock()
        self._grant = None
        self._in_flight = False
        self._next_refresh = 0
        self._snapshot = None
        self._read_phase = "waiting"
        self._timer = None

    def authorize(self, *, approved, generation, subject, horizon, cadence, duration, schedule=False):
        """Record a reviewed session policy without contacting the provider."""
        if (approved is not True or type(generation) is not int or type(subject) is not str or
                type(horizon) is not int or not 0 < horizon <= 7 * 86400 or
                type(cadence) is not int or type(duration) is not int or not 0 < cadence <= duration):
            raise GoogleCalendarFault('calendar-refresh-admission')
        with self._lock:
            status = self._authorization.status()
            if not self._matches(status, generation, subject):
                raise GoogleCalendarFault('calendar-refresh-admission')
            now = self._clock()
            self._grant = _CalendarRefreshGrant(generation, subject, horizon, cadence, now + duration)
            self._next_refresh = now
            self._snapshot = None
            self._read_phase = "waiting"
            self._cancel_timer()
            if schedule:
                self._schedule(self._grant, 0)

    def _cancel_timer(self):
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _schedule(self, grant, delay):
        timer = threading.Timer(delay, self._tick, args=(grant,))
        timer.daemon = True
        self._timer = timer
        timer.start()

    def _tick(self, grant):
        try:
            self.refresh_due(datetime.now(timezone.utc).replace(microsecond=0), expected=grant)
        finally:
            with self._lock:
                if self._current() is grant:
                    now = self._clock()
                    delay = min(grant.deadline - now, max(1, self._next_refresh - now))
                    self._schedule(grant, max(0, delay))

    def view(self, *, suggest_at=None, plan=None):
        with self._lock:
            if self._current() is None:
                return {'phase': 'paused'}
            if self._clock() >= self._next_refresh:
                return {'phase': 'waiting'}
            if self._snapshot is None:
                return {'phase': self._read_phase}
            (start, end), intervals = self._snapshot
            result = dict(phase='ready', start=start, end=end, count=len(intervals))
            if suggest_at is not None:
                result['suggestion'] = self._suggestion(start, end, intervals, suggest_at, plan=plan)
            return result

    @staticmethod
    def _suggestion(start, end, intervals, now, *, plan=None):
        from .day_plan import _gaps
        low, high = _window(start, end)
        busy = [(_instant(left), _instant(right)) for left, right in intervals]
        if plan is not None:
            plan_start, plan_end, blocks = availability_plan_windows(plan)
            low, high = max(low, plan_start), min(high, plan_end)
            busy.extend(blocks)
        first = max(low, now)
        if first >= high:
            return None
        for left, right in _gaps(first, high, sorted(busy)):
            rounded = left.replace(second=0, microsecond=0)
            delay = (-rounded.minute) % 5 or (5 if rounded < left else 0)
            rounded += timedelta(minutes=delay)
            finish = rounded + timedelta(minutes=30)
            if finish <= right:
                return dict(start=rounded.isoformat().replace('+00:00', 'Z'),
                            end=finish.isoformat().replace('+00:00', 'Z'))
        return None

    def operation_finished(self):
        with self._lock:
            return not self._in_flight

    def _matches(self, status, generation, subject):
        return (status['phase'] == 'connected' and status['generation'] == generation and
                status['subject'] == subject and
                'calendar-read' in status.get('granted_purposes', ('calendar-read',)))

    def _current(self):
        grant = self._grant
        if grant is not None and (self._clock() >= grant.deadline or
                not self._matches(self._authorization.status(), grant.generation, grant.subject)):
            self._grant = None
            self._snapshot = None
            self._cancel_timer()
        return self._grant

    def pause(self):
        with self._lock:
            self._grant = None
            self._snapshot = None
            self._cancel_timer()

    def snapshot(self):
        """Return a current completed read, including an explicitly empty window."""
        with self._lock:
            if self._current() is not None and self._clock() < self._next_refresh:
                return self._snapshot
            return None

    @staticmethod
    def _blocking_intervals(window, candidates):
        low, high = _window(*window)
        intervals = set()
        for row in candidates:
            if not row['blocks_time']:
                continue
            timing = row['timing']
            if timing['kind'] == 'all-day':
                first, last = 'start_instant', 'end_instant'
            else:
                first, last = 'start', 'end'
            left = max(low, _instant(timing[first]).astimezone(timezone.utc))
            right = min(high, _instant(timing[last]).astimezone(timezone.utc))
            intervals.add(tuple(bound.isoformat().replace('+00:00', 'Z') for bound in (left, right)))
        return frozenset(intervals)

    def refresh_due(self, now, *, expected=None):
        """Refresh at most once per approved cadence as driven by the app owner."""
        if type(now) is not datetime or now.utcoffset() != timedelta() or now.microsecond:
            raise GoogleCalendarFault('calendar-refresh-window')
        with self._lock:
            grant = self._current()
            if (grant is None or (expected is not None and expected is not grant)
                    or self._in_flight or self._clock() < self._next_refresh):
                return
            generation, subject = grant.generation, grant.subject
            start = now.astimezone(timezone.utc)
            try:
                end = start + timedelta(seconds=grant.horizon)
            except OverflowError:
                raise GoogleCalendarFault('calendar-refresh-window') from None
            window = (start.isoformat(), end.isoformat())
            self._in_flight = True
            self._next_refresh = self._clock() + grant.cadence
            self._snapshot = None
            self._read_phase = "waiting"

        def admitted(read_generation, read_subject, start, end):
            with self._lock:
                return ((read_generation, read_subject, start, end) == (generation, subject, *window)
                        and self._current() is grant)

        try:
            result = _read_primary(self._authorization, *window, generation=generation, subject=subject,
                                   admitted=admitted, busy_only=True)
            with self._lock:
                if self._current() is grant:
                    if result['usable_complete']:
                        self._snapshot = (window, self._blocking_intervals(window, result['candidates']))
                    else:
                        self._read_phase = "partial"
        except GoogleCalendarFault:
            with self._lock:
                if self._current() is grant:
                    self._read_phase = "read-unavailable"
        finally:
            with self._lock:
                self._in_flight = False


_REVIEW_FINGERPRINT = re.compile(r'[a-f0-9]{64}')


class _CalendarRetentionBusy(GoogleCalendarFault):
    pass


class CalendarRetentionStore:
    """One retained fingerprint baseline per connector in the owned broker."""

    def __init__(self, broker):
        if not isinstance(broker, Broker):
            raise TypeError('owned broker required')
        self._broker = broker

    def _apply(self, purpose, binding, operation, eligible, candidate=None, version=None):
        try:
            if purpose not in ('calendar', 'workspace'):
                raise ValueError()
            if operation != 'delete' and (type(binding) is not str or not _REVIEW_FINGERPRINT.fullmatch(binding)):
                raise ValueError()
            with self._broker.ownership(), database(self._broker.task_path) as db:
                self._broker._require_current(db)
                if not eligible():
                    raise ValueError()
                row = db.execute("SELECT value FROM meta WHERE key=?", (CALENDAR_RETAINED_REVIEW_KEY,)).fetchone()
                rows, current, epoch, now = self._broker._calendar_retention_records(db, row)
                entry = current.get(purpose)
                if operation != 'delete' and entry is not None and entry['binding'] != binding:
                    if operation != 'status':
                        raise ValueError()
                    entry = None
                if version is not None and (entry is None or digest(entry) != version):
                    raise ValueError()
                if operation == 'retain':
                    entry = dict(candidate, epoch=epoch, binding=binding, created=now,
                                 expires=now + CALENDAR_RETENTION_SECONDS)
                    current[purpose] = entry
                else:
                    if (operation != 'status' and candidate is not None and entry is not None
                            and (entry['start'],entry['end']) != candidate):
                        raise ValueError()
                    if operation == 'delete':
                        current.pop(purpose, None)
                if operation != 'status' and current != rows:
                    self._broker._write_calendar_retention_records(db, current)
                if not eligible():
                    raise ValueError()
                return entry, now
        except Busy:
            raise _CalendarRetentionBusy('calendar-retention-unavailable') from None
        except (OSError, ValueError, TypeError, Rejected, sqlite3.Error, OverflowError):
            raise GoogleCalendarFault('calendar-retention-unavailable') from None

    def retain(self, purpose, binding, window, occurrences, eligible):
        entry, _ = self._apply(purpose, binding, 'retain', eligible, dict(start=window[0], end=window[1],
            occurrences={key.hex(): item.hex() for key, item in occurrences.items()}))
        return entry

    def status(self, purpose, binding, eligible):
        entry, _ = self._apply(purpose, binding, 'status', eligible)
        if entry is None:
            return None
        return dict(start=entry['start'], end=entry['end'], expires=entry['expires'], retained_version=digest(entry))

    def restore(self, purpose, binding, window, eligible, *, version=None):
        return self._apply(purpose, binding, 'restore', eligible, window, version)

    def delete(self, purpose, window, eligible):
        return self._apply(purpose, None, 'delete', eligible, window)[0] is not None


@dataclass(frozen=True)
class _CalendarChangeBaseline:
    generation: int
    subject: str
    window: tuple
    expires: float
    occurrences: dict
    retained_digest: str = None


class CalendarChangeReview:
    """Compare a single approved primary window in the current provider session.

    The owner supplies an explicit decision for each read. The baseline holds
    occurrence fingerprints in memory and expires independently of refreshes.
    The result contains counts and no reusable source rows.
    """

    def __init__(self, authorization, *, retention=None, clock=time.monotonic):
        if isinstance(authorization, GoogleCalendarAuthorization):
            self._workspace = False
        elif isinstance(authorization, GoogleWorkspaceAuthorization) and 'calendar-read' in authorization.requested_purposes:
            self._workspace = True
        else:
            raise TypeError('calendar authorization required')
        self._authorization = authorization
        self._retention = retention
        self._clock = clock
        self._lock = threading.Lock()
        self._baseline = None
        self._expiry_timer = None
        self._paused = False
        self._operation = None

    def _binding(self, status):
        connector = 'workspace' if self._workspace else 'calendar'
        return digest([ISSUER, connector, self._authorization._client_id,
                       status['subject'], status['email'], OWNED_EVENT_SCOPE])

    def retained_operation(self, operation, *, confirmed, expected_generation, window=None, version=None):
        if (self._retention is None or (operation != 'retained-status' and confirmed is not True) or
                (operation in ('restore','delete-retained') and (type(window) is not tuple or len(window) != 2))):
            raise GoogleCalendarFault('calendar-retention-unavailable')
        with self._lock, self._authorization._lock:
            status = self._authorization._status()
            if ((operation not in ('retained-status', 'delete-saved') and self._operation is not None) or type(expected_generation) is not int
                    or status['generation'] != expected_generation):
                raise GoogleCalendarFault('calendar-retention-unavailable')
            connector = 'workspace' if self._workspace else 'calendar'

            def eligible():
                return self._authorization._status() == status

            if operation in ('delete-retained','delete-saved'):
                if operation == 'delete-retained':
                    _window(*window)
                deleted = self._retention.delete(connector, window, eligible)
                if operation == 'delete-saved' or (self._baseline is not None and self._baseline.window == window):
                    self._drop_baseline()
                    self._paused = False
                if operation == 'delete-saved' and self._operation is not None:
                    self._operation.set()
                return {'status': 'deleted-retained', 'existed': deleted}
            if not self.connected(status):
                raise GoogleCalendarFault('calendar-retention-unavailable')
            binding = self._binding(status)
            if operation == 'retained-status':
                saved = self._retention.status(connector, binding, eligible)
                return dict(status='retained-status', **saved) if saved else {'status': 'not-retained'}

            if operation == 'retain':
                if self._paused or not self._baseline_current(status, eligible=eligible):
                    raise GoogleCalendarFault('calendar-retention-unavailable')
                baseline = self._baseline
                stored = self._retention.retain(connector, binding, baseline.window, baseline.occurrences, eligible)
                if baseline.retained_digest is not None:
                    self._baseline = _CalendarChangeBaseline(baseline.generation, baseline.subject, baseline.window,
                        baseline.expires, baseline.occurrences, digest(stored))
                return {'status': 'retained', 'expires': stored['expires']}
            if operation == 'restore':
                _window(*window)
                stored, now = self._retention.restore(connector, binding, window, eligible, version=version)
                if stored is None:
                    raise GoogleCalendarFault('calendar-retention-unavailable')
                self._drop_baseline()
                self._paused = False
                expires = self._clock() + min(300, stored['expires'] - now)
                occurrences = {bytes.fromhex(key): bytes.fromhex(item) for key, item in stored['occurrences'].items()}
                self._install_baseline(status['generation'], status['subject'], (stored['start'], stored['end']),
                                       expires, occurrences, digest(stored))
                return {'status': 'restored', 'start': stored['start'], 'end': stored['end'],
                        'expires': stored['expires']}
            raise GoogleCalendarFault('calendar-retention-unavailable')

    def _install_baseline(self, generation, subject, window, expires, occurrences, retained_digest=None):
        self._baseline = _CalendarChangeBaseline(generation, subject, window, expires, occurrences, retained_digest)
        timer = threading.Timer(max(0, expires - self._clock()), lambda: self._expire(timer))
        timer.daemon = True
        self._expiry_timer = timer
        timer.start()

    def clear(self):
        with self._lock:
            self._drop_baseline()
            self._paused = False
            if self._operation is not None:
                self._operation.set()

    def pause(self):
        with self._lock:
            self._paused = True
            if self._operation is not None:
                self._operation.set()

    def resume(self, *, confirmed):
        with self._lock:
            if confirmed is not True or not self._paused or not self._baseline_current(self._authorization.status()):
                raise GoogleCalendarFault('calendar-change-review-unavailable')
            self._paused = False

    def _drop_baseline(self):
        self._baseline = None
        if self._expiry_timer is not None:
            self._expiry_timer.cancel()
            self._expiry_timer = None

    def _expire(self, timer):
        with self._lock:
            if self._expiry_timer is timer:
                self._drop_baseline()
                if self._operation is not None:
                    self._operation.set()

    def connected(self, status):
        return status['phase'] == 'connected' and (not self._workspace or 'calendar-read' in status['granted_purposes'])

    def _baseline_current(self, status, *, eligible=None):
        if self._baseline is None:
            return False
        if (self._clock() >= self._baseline.expires or not self.connected(status) or
                (status['generation'], status['subject']) != (self._baseline.generation, self._baseline.subject)):
            self._drop_baseline()
            return False
        baseline = self._baseline
        if baseline.retained_digest is not None:
            connector = 'workspace' if self._workspace else 'calendar'
            current = eligible if eligible is not None else lambda: self._authorization.status() == status
            try:
                saved, _ = self._retention.restore(connector, self._binding(status), baseline.window, current)
            except _CalendarRetentionBusy:
                raise
            except GoogleCalendarFault:
                saved = None
            if saved is None or digest(saved) != baseline.retained_digest:
                self._drop_baseline()
                return False
        return True

    def begin(self, start, end, *, confirmed, expected_generation=None):
        _window(start, end)
        return self._read((start, end), confirmed=confirmed, expected_generation=expected_generation)

    def refresh(self, *, confirmed, expected_generation=None):
        return self._read(None, confirmed=confirmed, expected_generation=expected_generation)

    def _read(self, window, *, confirmed, expected_generation):
        with self._lock:
            if confirmed is not True or (window is None and self._paused) or self._operation is not None:
                raise GoogleCalendarFault('calendar-change-review-unavailable')
            status = self._authorization.status()
            if (not self.connected(status) or (expected_generation is not None and
                    status['generation'] != expected_generation)):
                raise GoogleCalendarFault('calendar-change-review-unavailable')
            if window is None:
                try:
                    if not self._baseline_current(status):
                        raise GoogleCalendarFault('calendar-change-review-unavailable')
                except _CalendarRetentionBusy:
                    return {'status': 'busy'}
            previous = self._baseline if window is None else None
            if previous is None:
                self._drop_baseline()
                self._paused = False
            generation, subject = status['generation'], status['subject']
            window = previous.window if previous else window
            expires = previous.expires if previous else self._clock() + 300
            operation = self._operation = threading.Event()

        retention_busy = False

        def admitted(checked_generation, checked_subject, first, last):
            nonlocal retention_busy
            with self._lock:
                if (operation.is_set() or self._clock() >= expires or
                        (checked_generation, checked_subject) != (generation, subject) or
                        (first, last) != window):
                    return False
                try:
                    return previous is None or self._baseline_current(status)
                except _CalendarRetentionBusy:
                    retention_busy = True
                    return False

        try:
            result = _read_primary(self._authorization, *window, generation=generation, subject=subject,
                                   admitted=admitted)
            with self._lock:
                if (operation.is_set() or self._clock() >= expires or
                        self._authorization.status() != status or
                        (previous is not None and not self._baseline_current(status))):
                    raise GoogleCalendarFault('calendar-change-review-unavailable')
                if not result['usable_complete']:
                    return {'status': 'incomplete'}
                fingerprints = {}
                for candidate in result['candidates']:
                    key = hashlib.sha256(candidate['event_id'].encode()).digest()
                    timing = candidate['timing']
                    if timing['kind'] == 'instant':
                        timing = {name: _instant(timing[name]).astimezone(timezone.utc).isoformat()
                                  for name in ('start', 'end')}
                        timing['kind'] = 'instant'
                    payload = dict(candidate, timing=timing)
                    del payload['event_id']
                    fingerprints[key] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).digest()
                if previous is None:
                    self._install_baseline(generation, subject, window, expires, fingerprints)
                    return {'status': 'reviewed', 'count': len(fingerprints)}
                self._baseline = _CalendarChangeBaseline(generation, subject, window, expires, fingerprints, previous.retained_digest)
                before = previous.occurrences
                return {'status': 'compared', 'added': len(fingerprints.keys() - before.keys()),
                        'removed': len(before.keys() - fingerprints.keys()),
                        'changed': sum(before[key] != fingerprints[key] for key in before.keys() & fingerprints.keys())}
        except _CalendarRetentionBusy:
            return {'status': 'busy'}
        except GoogleCalendarFault:
            if not retention_busy:
                raise
            return {'status': 'busy'}
        finally:
            with self._lock:
                if self._operation is operation:
                    self._operation = None


class GoogleCalendarLoopback(_GoogleLoopback):
    _authorization_type = GoogleCalendarAuthorization


def reviewed_busy_intervals(result):
    """Return only exact confirmed busy intervals within a complete read."""
    if not result['usable_complete']:
        return frozenset()
    low, high = _window(result['start'], result['end'])
    intervals = set()
    for row in result['candidates']:
        timing = row['timing']
        if row['status'] != 'confirmed' or not row['blocks_time'] or timing['kind'] != 'instant':
            continue
        left, right = (_instant(timing[key]).astimezone(timezone.utc) for key in ('start', 'end'))
        if low <= left < right <= high and not any(t.second or t.microsecond for t in (left, right)):
            intervals.add(tuple(t.isoformat().replace('+00:00', 'Z') for t in (left, right)))
    return frozenset(intervals)


def check_control_result(value):
    fields = {'profile', 'generation', 'start', 'end', 'calendar', 'calendar_zone',
              'requested_event_types', 'candidates', 'omitted_count', 'page_complete',
              'usable_complete', 'covers_other_calendars'}
    if 'messages_reply_available' in value:
        fields.add('messages_reply_available')
        if value['messages_reply_available'] is not True or value.get('usable_complete') is not True:
            raise ValueError()
    if 'calendar_receipt' in value:
        fields.add('calendar_receipt')
        if (type(value['calendar_receipt']) is not str
                or not re.fullmatch('[a-f0-9]{32}', value['calendar_receipt'])):
            raise ValueError()
    if (set(value) != fields or value['profile'] != 'calendar-primary-window-v1'
            or type(value['generation']) is not int or not 0 <= value['generation'] < 2**63
            or value['calendar'] != 'primary' or value['requested_event_types'] != list(_TYPES)
            or value['covers_other_calendars'] is not False
            or type(value['page_complete']) is not bool or type(value['omitted_count']) is not int
            or value['omitted_count'] < 0 or type(value['candidates']) is not list
            or len(value['candidates']) + value['omitted_count'] > 50
            or value['usable_complete'] is not (value['page_complete'] and value['omitted_count'] == 0)):
        raise ValueError()
    rows = []
    for item in value['candidates']:
        if (type(item) is not dict or set(item) != {'event_id', 'status', 'title', 'timing', 'blocks_time'}
                or type(item['blocks_time']) is not bool or type(item['timing']) is not dict):
            raise ValueError()
        timing = item['timing']
        if timing.get('kind') == 'instant' and set(timing) == {'kind', 'start', 'end'}:
            start, end = {'dateTime':timing['start']}, {'dateTime':timing['end']}
        elif (timing.get('kind') == 'all-day' and set(timing) == {'kind', 'start', 'end_exclusive', 'zone', 'start_instant', 'end_instant'}
              and timing['zone'] == value['calendar_zone']):
            start, end = {'date':timing['start']}, {'date':timing['end_exclusive']}
        else:
            raise ValueError()
        rows.append(dict(id=item['event_id'], status=item['status'], summary=item['title'],
                         start=start, end=end, transparency='opaque' if item['blocks_time'] else 'transparent'))
    projected = primary_event_candidates(dict(kind='calendar#events', timeZone=value['calendar_zone'],
                                              items=rows), value['start'], value['end'])
    if (projected['candidates'] != value['candidates']
            or ('calendar_receipt' in value and not reviewed_busy_intervals(value))):
        raise ValueError()
    return value

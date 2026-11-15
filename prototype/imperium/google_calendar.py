"""Purpose-specific Google Calendar authorization and one bounded primary window."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import re
import unicodedata
from urllib.parse import urlencode

from .planning_time import _zone, parse_date, resolve_local


from .gmail_authorization import (EMAIL_SCOPE, _GoogleDesktopAuthorization, _GoogleHttpUnauthorized,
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

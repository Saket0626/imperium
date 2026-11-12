"""Join three supplied Canvas resources into cited instructor-role claims.

Pure supplied-resource decoding. No network, credentials, store, model, recipient
binding or account authority. Lists may be individual pages; never infer roster
completeness, current enrollment, or a unique professor from these resources.
"""
import hashlib
import json
import re
import unicodedata

from .canvas_assignment import (_Invalid, _bounded_values, _constant, _float,
                                _identity, _integer, _pairs, _preflight, _string)
from .source_contacts import _address

PROFILE = 'canvas-instructor-claims-v1'
CAP = 65536


def _load(content, shape):
    if type(content) is not bytes or not 1 <= len(content) <= CAP:
        raise _Invalid('input-bounds')
    try:
        text = content.decode('utf-8')
        _preflight(text)
        value = json.loads(text, object_pairs_hook=_pairs, parse_int=_integer,
                           parse_float=_float, parse_constant=_constant)
    except (UnicodeError, ValueError, RecursionError):
        raise _Invalid('json') from None
    _bounded_values(value)
    if type(value) is not shape or (shape is list and len(value) > 128):
        raise _Invalid('resource-shape')
    return value


def _id(resource, name):
    if type(resource) is not dict or name not in resource:
        raise _Invalid('required-field')
    return _identity(resource[name])[0]


def _text(resource, name, cap=256):
    if name not in resource:
        return {'state': 'missing'}
    if resource[name] is None:
        return {'state': 'null', 'value': None}
    return {'state': 'value', 'value': _string(resource[name], cap)}


def _cite(resources, label, pointer, value):
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False,
                           separators=(',', ':')).encode('utf-8')
    return {'basis': 'supplied-canvas-json-field-v1', 'resource': label,
            'resource_sha256': hashlib.sha256(resources[label]).hexdigest(),
            'pointer': pointer, 'value_sha256': hashlib.sha256(canonical).hexdigest()}


def canvas_instructor_claims(course_content, enrollments_content, users_content):
    """Explicit course ID join; no fuzzy name, login_id or role-name inference.

    Positive signed64 integer and canonical decimal-string IDs join by value;
    citations hash the original typed JSON values. Each teacher enrollment stays
    separate, including multiple sections/states for the same user. All dates
    remain unresolved literal claims. Unknown data is parsed/bounded but unread.
    """
    try:
        resources = dict(course=course_content, enrollments=enrollments_content,
                         users=users_content)
        course = _load(course_content, dict)
        enrollments = _load(enrollments_content, list)
        users = _load(users_content, list)
        course_id = _id(course, 'id')
        name = _string(course.get('name'), 256)
        course_fields = {k: _text(course, k) for k in ('name', 'original_name', 'course_code')}
        user_index = {}
        for index, user in enumerate(users):
            identity = _id(user, 'id')
            if identity in user_index:
                raise _Invalid('duplicate-user')
            _string(user.get('name'), 256)
            user_index[identity] = (index, user)
        rows, seen, other_count = [], set(), 0
        for index, enrollment in enumerate(enrollments):
            identity = _id(enrollment, 'id')
            if identity in seen:
                raise _Invalid('duplicate-enrollment')
            seen.add(identity)
            if _id(enrollment, 'course_id') != course_id:
                raise _Invalid('course-mismatch')
            user_id = _id(enrollment, 'user_id')
            enrollment_type = _string(enrollment.get('type'), 80)
            if enrollment_type != 'TeacherEnrollment':
                other_count += 1
                continue
            fields = {k: _text(enrollment, k) for k in
                      ('type', 'role', 'enrollment_state', 'start_at', 'end_at')}
            fields['course_section_id'] = {'state': 'missing'}
            if 'course_section_id' in enrollment:
                section_id, section_kind = _identity(enrollment['course_section_id'])
                fields['course_section_id'] = {'state': 'value', 'value': section_id,
                                               'kind': section_kind}
            citations = {k: _cite(resources, 'enrollments', '/' + str(index) + '/' + k,
                                  enrollment[k]) for k in
                         ('id', 'course_id', 'user_id', 'type', 'role',
                          'enrollment_state', 'course_section_id', 'start_at', 'end_at')
                         if k in enrollment}
            match = user_index.get(user_id)
            person = {'state': 'not-in-supplied-users', 'id': user_id}
            if match is not None:
                user_index_value, user = match
                base = '/' + str(user_index_value) + '/'
                email = _text(user, 'email', 512)
                # Missing/null/unsupported is not "no address exists". Never
                # substitute login_id, a name, or another user's address.
                if email['state'] == 'value' and not _address(email['value']):
                    email = {'state': 'unsupported', 'value': None}
                person = {'state': 'supplied-user', 'id': user_id,
                          'name': user['name'], 'email': email,
                          'citations': {k: _cite(resources, 'users', base + k, user[k])
                                        for k in ('id', 'name', 'email') if k in user}}
            rows.append({'enrollment_id': identity, 'user_id': user_id,
                         'fields': fields, 'citations': citations, 'person': person})
        return {'status': 'canvas-instructor-claims', 'profile': PROFILE,
                'course_id': course_id, 'course_name': name, 'course_fields': course_fields,
                'course_citations': {k: _cite(resources, 'course', '/' + k, course[k])
                                     for k in ('id', 'name', 'original_name', 'course_code')
                                     if k in course},
                'teacher_enrollments': rows, 'other_enrollment_count': other_count,
                'coverage': 'supplied resources only; pagination and roster completeness unknown',
                'authority': 'supplied claims; no authenticated identity or current applicability',
                'unresolved': ['institution-origin', 'authenticity', 'freshness', 'requester-enrollment',
                               'section-applicability', 'date-applicability', 'contact-deliverability'],
                'contact_verified': False, 'recipient_bound': False,
                'send_capable': False, 'schedule_eligible': False, 'effects': []}
    except _Invalid as error:
        return {'status': 'refused', 'reason': str(error)}


# The course-list decoder shares the same supplied-resource citation contract.
COURSE_PROFILE = 'canvas-course-claims-v1'
_COURSE_FIELDS = ('name', 'original_name', 'course_code', 'workflow_state',
           'start_at', 'end_at', 'time_zone')


def canvas_course_claims(content):
    """Preserve list order and distinct IDs; never choose by name/code alone.

    Integer and canonical decimal-string IDs have the same join identity, but
    citations retain their original JSON types. Duplicate identities refuse
    the whole response, even if their display names or qualifiers differ.
    Missing, null and literal fields remain distinct. Dates/zones/states are
    unresolved text, not current enrollment or session applicability.
    """
    try:
        courses = _load(content, list)
        rows, seen = [], set()
        resources = {'courses': content}
        for index, course in enumerate(courses):
            identity = _id(course, 'id')
            if identity in seen:
                raise _Invalid('duplicate-course')
            seen.add(identity)
            fields = {name: _text(course, name) for name in _COURSE_FIELDS}
            citations = {name: _cite(resources, 'courses',
                                    '/' + str(index) + '/' + name, course[name])
                         for name in ('id',) + _COURSE_FIELDS if name in course}
            rows.append({'course_id': identity, 'fields': fields,
                         'citations': citations})
        return dict(status='canvas-course-claims', profile=COURSE_PROFILE, courses=rows,
                    coverage='one supplied list; pagination and account coverage unknown',
                    authority='supplied claims; no authenticated identity or current enrollment',
                    unresolved=['institution-origin', 'authenticity', 'freshness',
                                'requester-enrollment', 'subject-selection',
                                'section-applicability', 'date-applicability'],
                    course_selected=False, contact_verified=False,
                    recipient_bound=False, send_capable=False,
                    schedule_eligible=False, effects=[])
    except _Invalid as error:
        return {'status': 'refused', 'reason': str(error)}


def canvas_course_code_pattern(course_clue):
    """Compile a bounded subject and optional catalog-number clue."""
    if type(course_clue) is not str or not 1 <= len(course_clue) <= 24:
        raise ValueError('canvas-course-clue')
    clue = re.fullmatch(r'([A-Za-z]{2,8})(?:[ -]?([0-9]{3,5}))?', course_clue.strip())
    if clue is None:
        raise ValueError('canvas-course-clue')

    subject, number = clue.groups()
    code_prefix = subject.upper() + r'[ -]*'
    if number is None:
        code_prefix += r'(?=[0-9]|[^A-Z]|$)'
    else:
        code_prefix += number + r'(?![0-9A-Z])'

    return re.compile(code_prefix, flags=re.ASCII)


def canvas_course_matcher(clue):
    """Match a catalog code or whole words in a returned course title."""
    if type(clue) is not str:
        raise ValueError('canvas-course-clue')
    clue = unicodedata.normalize('NFC', clue)
    try:
        valid_size = 2 <= len(clue.encode('utf-8')) <= 48
    except UnicodeEncodeError:
        valid_size = False
    if not valid_size:
        raise ValueError('canvas-course-clue')
    try:
        code = canvas_course_code_pattern(clue)
    except ValueError:
        code = None

    def title_word(word):
        return (2 <= len(word) <= 24 and unicodedata.category(word[0]).startswith('L')
                and all(unicodedata.category(char)[0] in ('L','M') for char in word[1:]))

    words = clue.split(' ')
    title = clue.casefold() if len(words) <= 4 and all(map(title_word, words)) else None
    if code is None and title is None:
        raise ValueError('canvas-course-clue')

    def word_character(char):
        return char == '_' or char.isalnum() or unicodedata.category(char).startswith('M')

    def matches(course_code, name):
        if code and code.match(course_code.strip().upper()):
            return True
        if title is None:
            return False
        normalized = unicodedata.normalize('NFC', ' '.join(name.split())).casefold()
        for found in re.finditer(re.escape(title), normalized):
            first, last = found.span()
            if (first == 0 or not word_character(normalized[first-1])) and (
                    last == len(normalized) or not word_character(normalized[last])):
                return True
        return False

    return matches


def canvas_student_sections(content, course_id, user_id):
    """Project exact active student enrollment section IDs from one page."""
    rows = _load(content, list)
    sections = set()
    for row in rows:
        if (_id(row, 'course_id') != course_id or _id(row, 'user_id') != user_id
                or row.get('type') != 'StudentEnrollment' or row.get('enrollment_state') != 'active'):
            raise _Invalid('student-enrollment-mismatch')
        sections.add(_id(row, 'course_section_id'))
    return dict(section_ids=sorted(sections, key=int), coverage_complete=False)


def canvas_course_time_zone(value):
    """Accept only a supported provider-supplied named time zone."""
    from .planning_time import TimeFault, _zone

    if (type(value) is not str or not 1 <= len(value) <= 80 or
            (value != 'UTC' and not re.fullmatch(r'[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+)+', value))
            or value.startswith(('posix/', 'right/'))):
        return None
    try:
        _zone(value)
    except TimeFault:
        return None
    return value


def canvas_syllabus_text(content, *, allow_missing=False):
    """Return inert syllabus text. The caller must bind it to the requested course."""
    from .canvas_assignment import _InstructionFragment

    try:
        course = _load(content, dict)
        identity = _id(course, 'id')
        body = course.get('syllabus_body')
        if allow_missing is True and (body is None or (type(body) is str and not body.strip())):
            result = dict(status='syllabus-unavailable', course_id=identity, contact_candidates=[],
                          omitted_contact_candidates=0, resource_sha256=hashlib.sha256(content).hexdigest())
            zone = canvas_course_time_zone(course.get('time_zone'))
            if zone is not None:
                result['course_time_zone'] = zone
            return result
        if type(body) is not str or not body.strip():
            raise _Invalid('syllabus-unavailable')
        fragment = _InstructionFragment()
        fragment.feed(body)
        value = fragment.instruction_text(limit=16384)
        if not value:
            raise _Invalid('syllabus-unavailable')
        candidates = []
        omitted = 0
        for number, line in enumerate(value.splitlines(), 1):
            for token in line.split():
                address = token.strip('()<>[],.;:')
                if not _address(address):
                    continue
                if len(candidates) < 32:
                    excerpt = line if len(line.encode('utf-8')) <= 256 else None
                    candidates.append(dict(address=address, line=number, excerpt=excerpt))
                else:
                    omitted += 1
        result = dict(status='extracted', course_id=identity, text=value,
                      contact_candidates=candidates, omitted_contact_candidates=omitted,
                      contact_verified=False, resource_sha256=hashlib.sha256(content).hexdigest(),
                      locator='/syllabus_body', omitted_link_destinations=fragment.omitted_links)
        zone = canvas_course_time_zone(course.get('time_zone'))
        if zone is not None:
            result['course_time_zone'] = zone
        return result
    except _Invalid as error:
        return dict(status='refused', reason=str(error))


ROSTER_PROFILE = 'supplied-canvas-roster-v1'
_ROSTER_FIELDS = ('course_json', 'enrollments_json', 'users_json')


def canvas_roster_claims(content):
    """Three explicitly supplied raw JSON strings, never reconstructed objects.

    The wrapper digest and each exact UTF-8 string digest bind field citations
    to their containing upload. This is no account, course choice or recipient.
    The selected-upload layer applies its smaller 16KiB whole-wrapper limit.
    """
    try:
        wrapper = _load(content, dict)
        if set(wrapper) != {'profile', *_ROSTER_FIELDS} or wrapper['profile'] != ROSTER_PROFILE:
            raise _Invalid('roster-profile')
        resources = [_string(wrapper[name], CAP).encode('utf-8') for name in _ROSTER_FIELDS]
        claims = canvas_instructor_claims(*resources)
        if claims['status'] != 'canvas-instructor-claims':
            raise _Invalid(claims['reason'])
        return dict(status='canvas-roster-claims', profile='supplied-canvas-roster-claims-v1',
                    wrapper_sha256=hashlib.sha256(content).hexdigest(), claims=claims,
                    resource_sha256={label:hashlib.sha256(raw).hexdigest() for label,raw in
                                     zip(('course','enrollments','users'),resources)},
                    resource_fields=dict(zip(('course','enrollments','users'),_ROSTER_FIELDS)),
                    course_selected=False, contact_verified=False, recipient_bound=False,
                    send_capable=False, schedule_eligible=False, effects=[])
    except _Invalid as error:
        return dict(status='refused', reason=str(error))


def canvas_event_instant(value):
    """Decode an offset timestamp with optional millisecond precision."""
    from datetime import timedelta
    from .planning_time import TimeFault, parse_instant

    match = (re.fullmatch(r'([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})'
                          r'(?:\.([0-9]{1,3}))?(Z|[+-][0-9]{2}:[0-9]{2})', value)
             if type(value) is str else None)
    if match is None:
        raise TimeFault('canvas-event-time')
    base, fraction, offset = match.groups()
    try:
        return parse_instant(base + offset, None) + timedelta(milliseconds=int((fraction or '0').ljust(3, '0')))
    except OverflowError:
        raise TimeFault('canvas-event-time') from None


def canvas_course_calendar(content, course, day, course_time_zone=None, section_id=None):
    """Project visible timed events for one course and its admitted student section."""
    from .planning_time import TimeFault, _zone

    zone = _zone(course_time_zone) if course_time_zone is not None else None

    context = 'course_' + course
    section = 'course_section_' + section_id if section_id is not None else None
    events, seen = [], set()
    rows = _load(content, list)
    for index, row in enumerate(rows):
        identity = _id(row, 'id')
        if identity in seen:
            raise _Invalid('duplicate-calendar-event')
        seen.add(identity)
        own_course = (row.get('context_code') == context
                      and row.get('effective_context_code') in (None, context)
                      and row.get('parent_event_id') is None)
        own_section = (section is not None and row.get('context_code') == section
                       and row.get('effective_context_code') == context)
        if (not (own_course or own_section)
                or row.get('workflow_state') != 'active' or row.get('hidden') is not False
                or row.get('all_day') is not False or row.get('appointment_group_id') is not None
                or row.get('blackout_date') is True
                or row.get('child_events_count') not in (0, None)):
            continue
        try:
            start = canvas_event_instant(row.get('start_at'))
            end = canvas_event_instant(row.get('end_at'))
            event_day = start.astimezone(zone).date().isoformat() if zone else row['start_at'][:10]
            if event_day != day or start >= end:
                continue
            title = _string(row.get('title'), 256)
            if any(unicodedata.category(char).startswith('C') for char in title):
                continue
        except (TimeFault, _Invalid):
            continue
        events.append(dict(event_id=identity, title=title, start_at=row['start_at'],
                           end_at=row['end_at'], locator=f'/{index}'))
    return dict(profile='canvas-course-calendar-candidates-v1', course_id=course, day=day,
                candidates=events[:20], omitted_count=len(rows) - min(len(events), 20),
                resource_sha256=hashlib.sha256(content).hexdigest(), coverage_complete=False)

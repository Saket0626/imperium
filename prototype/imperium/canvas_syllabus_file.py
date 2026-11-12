"""Course-bound file references and inert metadata from admitted Canvas responses.

A discovered link remains untrusted course content. This only proposes a fixed
Canvas metadata route. It neither follows the link nor authorizes file bytes.
"""
import hashlib
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

from imperium.canvas_instructors import _load
from imperium.canvas_connection_setup import CanvasPublicClient

_ID = r'[1-9][0-9]{0,18}'
_ROUTE = re.compile(r'/courses/('+_ID+r')/files/('+_ID+r')(?:/download)?')


def _identity(value):
    if type(value) is int and 0 < value < 2**63:
        return str(value)
    if type(value) is str and re.fullmatch(_ID, value) and int(value) < 2**63:
        return value
    raise ValueError('course file identity')


class _SyllabusLinks(HTMLParser):
    def __init__(self, origin, course):
        super().__init__(convert_charrefs=True)
        self.origin, self.course = origin, course
        self.files = []
        self.omitted = 0
        self.suppressed = []

    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','template'):
            self.suppressed.append(tag)
        if tag != 'a' or self.suppressed:
            return
        hrefs = [value for key, value in attrs if key == 'href']
        if len(hrefs) != 1 or type(hrefs[0]) is not str:
            self.omitted += 1
            return
        href = hrefs[0]
        if len(href) > 2048 or any(ord(char) < 33 or ord(char) > 126 for char in href):
            self.omitted += 1
            return
        try:
            parsed = urlsplit(href)
        except ValueError:
            self.omitted += 1
            return
        absolute = bool(parsed.scheme or parsed.netloc)
        if (parsed.query not in ('', 'wrap=1', 'download_frd=1') or parsed.fragment
                or '%' in parsed.path or parsed.username or parsed.password
                or absolute and (parsed.scheme != 'https' or 'https://'+parsed.netloc != self.origin)):
            self.omitted += 1
            return
        match = _ROUTE.fullmatch(parsed.path)
        if match is None or match[1] != self.course:
            self.omitted += 1
            return
        try:
            identity = _identity(match[2])
        except ValueError:
            self.omitted += 1
            return
        if identity not in self.files:
            if len(self.files) == 8:
                self.omitted += 1
                return
            self.files.append(identity)

    def handle_endtag(self, tag):
        if self.suppressed and self.suppressed[-1] == tag:
            self.suppressed.pop()


def syllabus_file_references(content, *, client, course_id):
    if type(client) is not CanvasPublicClient:
        raise ValueError('course publisher')
    course_id = _identity(course_id)
    course = _load(content, dict)
    if _identity(course.get('id')) != course_id or type(course.get('syllabus_body')) is not str:
        raise ValueError('course syllabus')
    body = course['syllabus_body']
    if len(body.encode('utf-8')) > 32768:
        raise ValueError('course syllabus size')
    links = _SyllabusLinks(client.origin, course_id)
    links.feed(body)
    links.close()
    return dict(profile='canvas-syllabus-file-references-v1', course_id=course_id,
        source_sha256=hashlib.sha256(content).hexdigest(), source_pointer='/syllabus_body',
        references=[dict(file_id=identity, metadata_route=f'/api/v1/courses/{course_id}/files/{identity}')
                    for identity in links.files], omitted_links=links.omitted,
        membership_verified=False, bytes_admitted=False, recipient_verified=False)


def syllabus_file_metadata(content, *, client, course_id, file_id):
    """Project inert metadata after an admitted exact course-file GET."""
    if type(client) is not CanvasPublicClient:
        raise ValueError('course publisher')
    course_id, file_id = _identity(course_id), _identity(file_id)
    metadata = _load(content, dict)
    if _identity(metadata.get('id')) != file_id:
        raise ValueError('course file mismatch')
    label = metadata.get('display_name')
    if (type(label) is not str or not label or len(label.encode('utf-8')) > 256 or not label.isprintable()):
        raise ValueError('course file label')
    size = metadata.get('size')
    if type(size) is not int or not 0 <= size < 2**63:
        raise ValueError('course file size')
    mime = metadata.get('content-type')
    if type(mime) is not str or not re.fullmatch(r'[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+', mime):
        raise ValueError('course file type')
    flags = {}
    for key in ('locked_for_user', 'hidden_for_user'):
        value = metadata.get(key)
        if value is not None and type(value) is not bool:
            raise ValueError('course file access')
        flags[key] = value
    access = 'blocked' if any(value is True for value in flags.values()) else (
        'reported-available' if all(value is False for value in flags.values()) else 'unknown')
    destination = dict(kind='unavailable', host=None)
    value = metadata.get('url')
    if type(value) is str and len(value) <= 4096 and value.isascii() and all(32 < ord(c) < 127 for c in value):
        try:
            url = urlsplit(value)
            if (url.scheme == 'https' and url.hostname and not url.username and not url.password
                    and url.port in (None, 443) and not url.fragment):
                destination = dict(kind='same-origin' if url.hostname == urlsplit(client.origin).hostname else 'other-host',
                                   host=url.hostname)
        except ValueError:
            pass
    return dict(profile='canvas-syllabus-file-metadata-v1', course_id=course_id, file_id=file_id,
        source_sha256=hashlib.sha256(content).hexdigest(), display_name=label, declared_mime=mime,
        declared_size=size, access=access, destination=destination, bytes_admitted=False,
        pdf_bytes_verified=False, recipient_verified=False)


def check_file_metadata(value, *, origin):
    fields = {'profile','origin','course_id','file_id','source_sha256','display_name','declared_mime',
              'declared_size','access','destination','bytes_admitted','pdf_bytes_verified','recipient_verified'}
    if (type(value) is not dict or set(value) != fields or value['profile'] != 'canvas-syllabus-file-metadata-v1'
            or value['origin'] != origin or _identity(value['course_id']) != value['course_id']
            or _identity(value['file_id']) != value['file_id']
            or type(value['source_sha256']) is not str or not re.fullmatch('[a-f0-9]{64}', value['source_sha256'])
            or type(value['display_name']) is not str or not value['display_name'].isprintable()
            or not 1 <= len(value['display_name'].encode('utf-8')) <= 256
            or type(value['declared_mime']) is not str
            or not re.fullmatch(r'[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+', value['declared_mime'])
            or type(value['declared_size']) is not int or not 0 <= value['declared_size'] < 2**63
            or value['access'] not in ('blocked','reported-available','unknown')
            or any(value[key] is not False for key in ('bytes_admitted','pdf_bytes_verified','recipient_verified'))):
        raise ValueError('course file metadata envelope')
    destination = value['destination']
    if (type(destination) is not dict or set(destination) != {'kind','host'}
            or destination['kind'] not in ('unavailable','same-origin','other-host')):
        raise ValueError('course file destination')
    host = destination['host']
    if destination['kind'] == 'unavailable':
        if host is not None:
            raise ValueError('course file destination')
    elif (type(host) is not str or not re.fullmatch('[a-z0-9.-]{1,253}', host)
            or (destination['kind'] == 'same-origin') != (host == urlsplit(origin).hostname)):
        raise ValueError('course file destination')
    return value

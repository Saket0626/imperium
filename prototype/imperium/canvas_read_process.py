"""Owned-process Canvas GET driver for POSIX. No account setup or startup.

Token travels only through a bounded stdin frame, never command/env/files/logs.
Same-user processes and retained references are not contained or physically
erased. Parent cancellation cannot recall an already transmitted GET. Process
creation/kill and OS scheduling are not hard real-time guarantees.
"""
import base64
import json
import math
import os
from pathlib import Path
import re
import select
import struct
import subprocess
import sys
import threading
import time

REQUEST_CAP, RESPONSE_CAP = 8192, 90000
_EVENT = type(threading.Event())


class CanvasWorkerFault(ValueError):
    pass


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('duplicate')
        result[key] = value
    return result


def _request(origin, path, token, timeout):
    from imperium.canvas_read import _assignment_request, _calendar_path, _origin, _path, _TOKEN
    _origin(origin)
    if type(path) is not str or len(path) > 320:
        raise ValueError('path')
    assignment_list = _assignment_request(path)
    if len(path) > 256 and assignment_list is None:
        raise ValueError('path')
    valid = path == _path('courses', None)
    match = re.fullmatch(r'/api/v1/courses/([1-9][0-9]{0,18})(.*)', path)
    if match:
        valid = any(path == _path(op, match[1]) for op in
                    ('course', 'course-assignments', 'course-syllabus', 'teacher-enrollments', 'teacher-users'))
    if assignment_list is not None:
        valid = True
    student = re.fullmatch(
        r'/api/v1/courses/([1-9][0-9]{0,18})/enrollments\?type%5B%5D=StudentEnrollment'
        r'&state%5B%5D=active&user_id=([1-9][0-9]{0,18})&per_page=100', path)
    if student:
        valid = path == _path('student-enrollments', student[1], user_id=student[2])
    assignment = re.fullmatch(r'/api/v1/courses/([1-9][0-9]{0,18})/assignments/([1-9][0-9]{0,18})', path)
    if assignment:
        valid = path == _path('assignment', assignment[1], assignment[2])
    attachment = re.fullmatch(r'/api/v1/courses/([1-9][0-9]{0,18})/files/([1-9][0-9]{0,18})', path)
    if attachment:
        valid = path == _path('course-file-metadata', attachment[1], file_id=attachment[2])
    calendar = re.match(r'/api/v1/calendar_events\?type=event&context_codes%5B%5D=course_'
                        r'([1-9][0-9]{0,18})&start_date=([0-9TZ:-]{10,20})&end_date=([0-9TZ:-]{10,20})&', path)
    if calendar:
        valid = path == _calendar_path(*calendar.groups())
    if (not valid or type(token) is not str or not 1 <= len(token) <= 4096
            or not _TOKEN.fullmatch(token) or type(timeout) not in (int, float)
            or not math.isfinite(timeout) or not 0 < timeout <= 5):
        raise ValueError('request')
    return dict(origin=origin, path=path, token=token, timeout=timeout)


def _frame(value, cap):
    data = json.dumps(value, ensure_ascii=True, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')
    if not 1 <= len(data) <= cap:
        raise ValueError('bounds')
    return struct.pack('>I', len(data)) + data


def _reply(raw):
    if len(raw) < 4:
        raise ValueError('frame')
    size = struct.unpack('>I', raw[:4])[0]
    if not 1 <= size <= RESPONSE_CAP or len(raw) != size + 4:
        raise ValueError('frame')
    value = json.loads(raw[4:].decode('utf-8'), object_pairs_hook=_pairs)
    from imperium.canvas_read import _assignment_page_key
    fields = {'status', 'content_type', 'encoding', 'body'}
    if type(value) is not dict or set(value) not in (fields, fields | {'next_page'}):
        raise ValueError('reply')
    if (type(value['status']) is not int or value['status'] != 200
            or type(value['content_type']) is not str or len(value['content_type']) > 256
            or (value['encoding'] is not None and type(value['encoding']) is not str)
            or (type(value['encoding']) is str and len(value['encoding']) > 80)
            or type(value['body']) is not str or len(value['body']) > 87384):
        raise ValueError('reply')
    body = base64.b64decode(value['body'], validate=True)
    if not 1 <= len(body) <= 65536:
        raise ValueError('body')
    result = value['status'], value['content_type'], value['encoding'], body
    if 'next_page' in value:
        if not _assignment_page_key(value['next_page']):
            raise ValueError('next page')
        return result + (value['next_page'],)
    return result


class CanvasProcessTransport:
    # Trusted component profiles may reuse the owned lifecycle with their own
    # closed wire decoder. No profile is selected from a page or wire request.
    _request_cap, _response_cap = REQUEST_CAP, RESPONSE_CAP
    _validate_request = staticmethod(_request)
    _encode_request = staticmethod(_frame)
    _decode_reply = staticmethod(_reply)

    def _command(self):
        return [sys.executable, '-I', '-S', str(Path(__file__).resolve())]

    def __init__(self, *, _popen=subprocess.Popen):
        self._popen = _popen
        self._lock = threading.Lock()
        self._event, self._closed, self._unreaped = None, False, None

    def close(self):
        with self._lock:
            self._closed = True
            if self._event is not None:
                self._event.set()

    def read(self, origin, path, token, timeout, *, cancel):
        if type(cancel) is not _EVENT:
            raise CanvasWorkerFault('canvas-worker-event')
        failed, result, process = False, None, None
        with self._lock:
            if self._closed or self._unreaped is not None or self._event is not None or cancel.is_set():
                raise CanvasWorkerFault('canvas-worker-unavailable')
            self._event = cancel
        try:
            request = self._validate_request(origin, path, token, timeout)
            packet = self._encode_request(request, self._request_cap)
            deadline = time.monotonic() + timeout
            if cancel.is_set():
                raise ValueError('cancelled')
            command = self._command()
            process = self._popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, bufsize=0, close_fds=True, cwd='/', env={})
            os.set_blocking(process.stdin.fileno(), False)
            os.set_blocking(process.stdout.fileno(), False)
            sent, output, eof = 0, bytearray(), False
            while True:
                remaining = deadline - time.monotonic()
                if cancel.is_set() or remaining <= 0:
                    raise ValueError('cancelled-or-expired')
                if eof and process.poll() is not None:
                    break
                reads = [] if eof else [process.stdout]
                writes = [process.stdin] if sent < len(packet) else []
                readable, writable, _ = select.select(reads, writes, [], min(.025, remaining))
                if writable:
                    if cancel.is_set() or time.monotonic() >= deadline:
                        raise ValueError('late-input')
                    try:
                        count = os.write(process.stdin.fileno(), packet[sent:])
                    except BlockingIOError:
                        count = 0
                    sent += count
                    if sent == len(packet):
                        process.stdin.close()
                if readable:
                    try:
                        block = os.read(process.stdout.fileno(), 4096)
                    except BlockingIOError:
                        continue
                    if not block:
                        eof = True
                    else:
                        output.extend(block)
                        if len(output) > self._response_cap + 4:
                            raise ValueError('bounds')
                        if len(output) >= 4 and not 1 <= struct.unpack('>I', output[:4])[0] <= self._response_cap:
                            raise ValueError('bounds')
            if process.returncode != 0 or sent != len(packet):
                raise ValueError('worker')
            result = self._decode_reply(bytes(output))
            if cancel.is_set() or time.monotonic() >= deadline:
                raise ValueError('late')
        except Exception:
            failed = True
        finally:
            if process is not None:
                try:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=.5)
                except Exception:
                    failed = True
                    with self._lock:
                        self._unreaped = process  # poison future calls; retain owned handle
                for pipe in (process.stdin, process.stdout):
                    try:
                        pipe.close()
                    except Exception:
                        failed = True
            with self._lock:
                if self._closed or self._event is not cancel or cancel.is_set():
                    failed = True
                self._event = None
        if failed:
            raise CanvasWorkerFault('canvas-worker-unavailable')
        return result


def worker_main(*, _get=None):
    """Closed one-request child; parent owns deadline/pipe/output/exit limits."""
    try:
        from imperium.canvas_read import _assignment_page_key, _https_get
        header = sys.stdin.buffer.read(4)
        if len(header) != 4:
            return 1
        size = struct.unpack('>I', header)[0]
        if not 1 <= size <= REQUEST_CAP:
            return 1
        data = sys.stdin.buffer.read(size)
        if len(data) != size or sys.stdin.buffer.read(1):
            return 1
        value = json.loads(data.decode('utf-8'), object_pairs_hook=_pairs)
        if type(value) is not dict or set(value) != {'origin', 'path', 'token', 'timeout'}:
            return 1
        request = _request(**value)
        response = (_https_get if _get is None else _get)(**request)
        if type(response) is not tuple or len(response) not in (4, 5):
            return 1
        status, kind, encoding, body = response[:4]
        if (type(status) is not int or status != 200 or type(kind) is not str
                or len(kind) > 256 or type(body) is not bytes or not 1 <= len(body) <= 65536
                or (encoding is not None and (type(encoding) is not str or len(encoding) > 80))):
            return 1
        reply = dict(status=status, content_type=kind, encoding=encoding,
                     body=base64.b64encode(body).decode('ascii'))
        if len(response) == 5:
            if not _assignment_page_key(response[4]):
                return 1
            reply['next_page'] = response[4]
        sys.stdout.buffer.write(_frame(reply, RESPONSE_CAP))
        sys.stdout.buffer.flush()
        return 0
    except Exception:
        return 1


# Separate closed POST profile; the original GET request/worker remain unchanged.
TOKEN_REQUEST_CAP, TOKEN_BODY_CAP, TOKEN_REPLY_CAP = 12288, 16384, 24576


def _token_request(client, fields, timeout):
    from imperium.canvas_connection_setup import CanvasPublicClient, _OPAQUE, _TOKEN
    if (type(client) is not CanvasPublicClient or type(fields) is not dict
            or type(timeout) not in (int, float) or not math.isfinite(timeout)
            or not 0 < timeout <= 30):
        raise ValueError('token-request')
    if any(type(fields.get(k)) is not str for k in ('grant_type', 'client_id', 'redirect_uri')):
        raise ValueError('token-request')
    kind = fields.get('grant_type')
    expected = {'grant_type', 'client_id', 'redirect_uri'}
    if kind == 'authorization_code':
        expected |= {'code', 'code_verifier'}
        code, verifier = fields.get('code'), fields.get('code_verifier')
        if (type(code) is not str or not _OPAQUE.fullmatch(code)
                or type(verifier) is not str or not re.fullmatch(r'[A-Za-z0-9._~-]{43,128}', verifier)):
            raise ValueError('token-request')
    elif kind == 'refresh_token':
        token = fields.get('refresh_token')
        if type(token) is not str or not 1 <= len(token) <= 4096 or not _TOKEN.fullmatch(token):
            raise ValueError('token-request')
        expected.add('refresh_token')
    else:
        raise ValueError('token-request')
    if (set(fields) != expected or fields['client_id'] != client.client_id
            or fields['redirect_uri'] != client.callback):
        raise ValueError('token-request')
    return dict(profile='canvas-public-token-request-v1', origin=client.origin,
        client_id=client.client_id, callback=client.callback, scopes=list(client.scopes),
        fields=dict(fields), timeout=timeout)


def _token_https_post(client, fields, timeout):
    import http.client
    from urllib.parse import urlencode, urlsplit
    from imperium.canvas_read import _verified_tls_context
    _token_request(client, fields, timeout)
    body = urlencode(fields).encode('ascii')
    connection = http.client.HTTPSConnection(urlsplit(client.origin).hostname, port=443,
        timeout=timeout, context=_verified_tls_context())
    try:
        connection.request('POST', '/login/oauth2/token', body=body, headers={
            'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json', 'Accept-Encoding': 'identity'})
        response = connection.getresponse()
        kind, encoding = response.getheader('Content-Type'), response.getheader('Content-Encoding')
        if (type(response.status) is not int or response.status != 200 or type(kind) is not str or len(kind) > 256
                or kind.split(';')[0].strip().lower() != 'application/json'
                or encoding not in (None, 'identity')):
            raise ValueError('token-response')
        raw = response.read(TOKEN_BODY_CAP + 1)
        if type(raw) is not bytes or not 1 <= len(raw) <= TOKEN_BODY_CAP:
            raise ValueError('token-response')
        return raw
    finally:
        connection.close()


def _token_reply(raw):
    if len(raw) < 4:
        raise ValueError('token-frame')
    size = struct.unpack('>I', raw[:4])[0]
    if not 1 <= size <= TOKEN_REPLY_CAP or len(raw) != size + 4:
        raise ValueError('token-frame')
    value = json.loads(raw[4:].decode('utf-8'), object_pairs_hook=_pairs)
    if type(value) is not dict or set(value) != {'profile', 'body'} or value['profile'] != 'canvas-public-token-response-v1':
        raise ValueError('token-frame')
    if type(value['body']) is not str or len(value['body']) > 21848:
        raise ValueError('token-frame')
    body = base64.b64decode(value['body'], validate=True)
    if not 1 <= len(body) <= TOKEN_BODY_CAP:
        raise ValueError('token-frame')
    return body


class CanvasTokenProcessTransport:
    """Owned, one-flight token POST worker, bound to publisher config.

    No child/network on construction. Secret material travels in bounded pipes,
    not argv/env/files/logs. Cancellation cannot recall provider dispatch, erase
    copies or guarantee hard process deadlines. An unreaped child poisons reuse.
    This is not an OS sandbox against same-user mutation or process inspection.
    """
    def __init__(self, client, *, _popen=subprocess.Popen):
        from imperium.canvas_connection_setup import CanvasPublicClient
        if type(client) is not CanvasPublicClient or not callable(_popen):
            raise CanvasWorkerFault('canvas-token-configuration')
        self._client, self._popen = client, _popen
        self._lock = threading.Lock()
        self._event, self._closed, self._unreaped = None, False, None

    def close(self):
        with self._lock:
            self._closed = True
            if self._event is not None:
                self._event.set()

    def snapshot(self):
        with self._lock:
            return dict(profile='canvas-token-worker-state-v1', closed=self._closed,
                in_flight=self._event is not None, cleanup_uncertain=self._unreaped is not None)

    def __call__(self, origin, fields, *, cancel, timeout):
        if type(cancel) is not _EVENT:
            raise CanvasWorkerFault('canvas-token-event')
        failed, result, process = False, None, None
        with self._lock:
            if self._closed or self._unreaped is not None or self._event is not None or cancel.is_set():
                raise CanvasWorkerFault('canvas-token-worker-unavailable')
            self._event = cancel
        try:
            if type(origin) is not str or origin != self._client.origin:
                raise ValueError('token-origin')
            request = _token_request(self._client, fields, timeout)
            packet = _frame(request, TOKEN_REQUEST_CAP)
            deadline = time.monotonic() + timeout
            if cancel.is_set():
                raise ValueError('token-cancelled')
            command = [sys.executable, '-I', '-S', '-B', str(Path(__file__).resolve()), '--canvas-token-exchange-v1']
            process = self._popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, bufsize=0, close_fds=True, cwd='/', env={})
            os.set_blocking(process.stdin.fileno(), False)
            os.set_blocking(process.stdout.fileno(), False)
            sent, output, eof = 0, bytearray(), False
            while True:
                remaining = deadline - time.monotonic()
                if cancel.is_set() or remaining <= 0:
                    raise ValueError('token-cancelled-or-expired')
                if eof and process.poll() is not None:
                    break
                readable, writable, _ = select.select([] if eof else [process.stdout],
                    [process.stdin] if sent < len(packet) else [], [], min(.025, remaining))
                if writable:
                    if cancel.is_set() or time.monotonic() >= deadline:
                        raise ValueError('token-late-input')
                    try:
                        sent += os.write(process.stdin.fileno(), packet[sent:])
                    except BlockingIOError:
                        pass
                    if sent == len(packet):
                        process.stdin.close()
                if readable:
                    try:
                        block = os.read(process.stdout.fileno(), 4096)
                    except BlockingIOError:
                        continue
                    if not block:
                        eof = True
                    else:
                        output.extend(block)
                        if len(output) > TOKEN_REPLY_CAP + 4:
                            raise ValueError('token-output')
                        if len(output) >= 4 and not 1 <= struct.unpack('>I', output[:4])[0] <= TOKEN_REPLY_CAP:
                            raise ValueError('token-output')
            if process.returncode != 0 or sent != len(packet):
                raise ValueError('token-worker')
            result = _token_reply(bytes(output))
            if cancel.is_set() or time.monotonic() >= deadline:
                raise ValueError('token-late')
        except Exception:
            failed = True
        finally:
            if process is not None:
                try:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=.5)
                except Exception:
                    failed = True
                    with self._lock:
                        self._unreaped = process
                for pipe in (process.stdin, process.stdout):
                    try:
                        pipe.close()
                    except Exception:
                        failed = True
            with self._lock:
                if self._closed or self._event is not cancel or cancel.is_set():
                    failed = True
                self._event = None
        if failed:
            raise CanvasWorkerFault('canvas-token-worker-unavailable')
        return result


class _TokenWorkerDeadline:
    """Fail the child closed independently of a living parent's I/O deadline.

    This limits an orphaned/dribbling POST under ordinary scheduling; it is not
    a hard real-time guarantee and cannot recall remote provider effects.
    """
    def __init__(self, timeout):
        self._timer = threading.Timer(timeout, lambda: os._exit(1))
        self._timer.daemon = True
        self._timer.start()

    def close(self):
        self._timer.cancel()
        self._timer.join()


def token_worker_main(*, _post=None):
    """One closed framed request; no endpoint, method, header or secret arguments."""
    watchdog = None
    try:
        from imperium.canvas_connection_setup import CanvasPublicClient
        header = sys.stdin.buffer.read(4)
        if len(header) != 4:
            return 1
        size = struct.unpack('>I', header)[0]
        if not 1 <= size <= TOKEN_REQUEST_CAP:
            return 1
        raw = sys.stdin.buffer.read(size)
        if len(raw) != size or sys.stdin.buffer.read(1):
            return 1
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs)
        if (type(value) is not dict or set(value) != {'profile','origin','client_id','callback','scopes','fields','timeout'}
                or value['profile'] != 'canvas-public-token-request-v1' or type(value['scopes']) is not list):
            return 1
        client = CanvasPublicClient(value['origin'], value['client_id'], value['callback'], tuple(value['scopes']))
        _token_request(client, value['fields'], value['timeout'])
        watchdog = _TokenWorkerDeadline(value['timeout'])
        body = (_token_https_post if _post is None else _post)(client, value['fields'], value['timeout'])
        if type(body) is not bytes or not 1 <= len(body) <= TOKEN_BODY_CAP:
            return 1
        packet = _frame(dict(profile='canvas-public-token-response-v1', body=base64.b64encode(body).decode('ascii')), TOKEN_REPLY_CAP)
        sys.stdout.buffer.write(packet)
        sys.stdout.buffer.flush()
        return 0
    except Exception:
        return 1
    finally:
        if watchdog is not None:
            watchdog.close()


if __name__ == '__main__':
    # Admit only this packaged product's source parent, not cwd/site packages.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if sys.argv[1:] == ['--canvas-token-exchange-v1']:
        raise SystemExit(token_worker_main())
    if sys.argv[1:]:
        raise SystemExit(1)
    raise SystemExit(worker_main())

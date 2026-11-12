"""Owned byte transport for one exact course PDF download, not yet UI-adopted.

No cookies, redirects, retries, account discovery or auto startup. This module
is not yet in a source release and grants no account access. The caller must
bind a separate current byte grant to the source account and metadata snapshot.
The child has credentials for its single Canvas origin; a later token-free
parser requires an independent containment boundary. A process is not a sandbox.
"""
import base64
import http.client
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

if __name__ == '__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from imperium.canvas_read_process import CanvasProcessTransport, _frame, _pairs

DOWNLOAD_SCOPE = 'url:GET|/courses/:course_id/files/:file_id/download'
BODY_CAP = 1024 * 1024
REQUEST_CAP, RESPONSE_CAP = 8192, 1400000
_ROUTE = re.compile(r'/courses/([1-9][0-9]{0,18})/files/([1-9][0-9]{0,18})/download')


def download_path(course_id, file_id):
    from imperium.canvas_syllabus_file import _identity
    return f'/courses/{_identity(course_id)}/files/{_identity(file_id)}/download'


def _request(origin, path, token, timeout):
    from imperium.canvas_read import _origin, _TOKEN
    _origin(origin)
    match = _ROUTE.fullmatch(path) if type(path) is str else None
    if (match is None or path != download_path(*match.groups())
            or type(token) is not str or not 1 <= len(token) <= 4096 or not _TOKEN.fullmatch(token)
            or type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0 < timeout <= 5):
        raise ValueError('canvas-file-request')
    return dict(origin=origin,path=path,token=token,timeout=timeout)


def _pdf_response(status, content_type, encoding, body):
    if (type(status) is not int or status != 200 or content_type != 'application/pdf'
            or encoding not in (None,'identity') or type(body) is not bytes
            or not 5 <= len(body) <= BODY_CAP or not body.startswith(b'%PDF-')):
        raise ValueError('canvas-file-response')
    # A magic header establishes only an eligible input to a later parser.
    return status,content_type,encoding,body


def _reply(raw):
    import struct
    if len(raw) < 4:
        raise ValueError('canvas-file-frame')
    size=struct.unpack('>I',raw[:4])[0]
    if not 1 <= size <= RESPONSE_CAP or len(raw) != size+4:
        raise ValueError('canvas-file-frame')
    value=json.loads(raw[4:].decode('utf-8'),object_pairs_hook=_pairs)
    if (type(value) is not dict or set(value) != {'status','content_type','encoding','body'}
            or type(value['body']) is not str or len(value['body']) > 4*((BODY_CAP+2)//3)):
        raise ValueError('canvas-file-frame')
    body=base64.b64decode(value['body'],validate=True)
    return _pdf_response(value['status'],value['content_type'],value['encoding'],body)


def _https_pdf(origin, path, token, timeout):
    from imperium.canvas_read import _verified_tls_context
    channel=http.client.HTTPSConnection(urlsplit(origin).hostname,port=443,timeout=timeout,
                                        context=_verified_tls_context())
    try:
        channel.request('GET',path,headers={'Authorization':'Bearer '+token,
            'Accept':'application/pdf','Accept-Encoding':'identity'})
        response=channel.getresponse()
        # Refuse before reading even the redirect body or its Location header.
        if response.status != 200:
            raise ValueError('canvas-file-status')
        kind,encoding=response.getheader('Content-Type'),response.getheader('Content-Encoding')
        length=response.getheader('Content-Length')
        if (kind != 'application/pdf' or encoding not in (None,'identity')
                or length is not None and (not re.fullmatch('[0-9]{1,10}',length)
                                          or not 5 <= int(length) <= BODY_CAP)):
            raise ValueError('canvas-file-headers')
        body=response.read(BODY_CAP+1)
        if length is not None and len(body) != int(length):
            raise ValueError('canvas-file-length')
        return _pdf_response(response.status,kind,encoding,body)
    finally:
        channel.close()


class CanvasFileProcessTransport(CanvasProcessTransport):
    _request_cap, _response_cap = REQUEST_CAP, RESPONSE_CAP
    _validate_request = staticmethod(_request)
    _decode_reply = staticmethod(_reply)

    def _command(self):
        return [sys.executable,'-I','-S','-B',str(Path(__file__).resolve())]

    def cleanup_confirmed(self):
        with self._lock:
            if not self._closed or self._event is not None:
                return False
            if self._unreaped is not None:
                try:
                    if self._unreaped.poll() is None:return False
                except Exception:
                    return False
                self._unreaped=None
            return True



def worker_main(*, _get=None):
    import struct
    try:
        header=sys.stdin.buffer.read(4)
        if len(header) != 4:
            return 1
        size=struct.unpack('>I',header)[0]
        if not 1 <= size <= REQUEST_CAP:
            return 1
        data=sys.stdin.buffer.read(size)
        if len(data) != size or sys.stdin.buffer.read(1):
            return 1
        value=json.loads(data.decode('utf-8'),object_pairs_hook=_pairs)
        if type(value) is not dict or set(value) != {'origin','path','token','timeout'}:
            return 1
        request=_request(**value)
        status,kind,encoding,body=_pdf_response(*(_https_pdf if _get is None else _get)(**request))
        reply=dict(status=status,content_type=kind,encoding=encoding,body=base64.b64encode(body).decode('ascii'))
        sys.stdout.buffer.write(_frame(reply,RESPONSE_CAP));sys.stdout.buffer.flush()
        return 0
    except Exception:
        return 1


if __name__ == '__main__':
    if sys.argv[1:]:
        raise SystemExit(1)
    raise SystemExit(worker_main())

"""Closed native wire wrapper. No installed host, HTTP, Chrome or subprocess.

A future runner must supply the origin from Chrome's native invocation, never
from a web page or wire message. EOF/error disconnect invalidates pending work.
"""
import threading

from .browser_bridge import encode_frame, read_frame
from .runtime import RuntimeFault


class NativeConnection:
    def __init__(self, bridge, origin):
        self._bridge = bridge
        self._origin = origin
        self._session = None
        self._closed = False
        self._lock = threading.RLock()

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                self._bridge.disconnect(self._session)

    def handle(self, message):
        with self._lock:
            try:
                return self._handle(message)
            except BaseException:
                self.close()
                raise

    def _handle(self, message):
        if self._closed:
            raise RuntimeFault('bridge-connection-closed')
        if type(message) is not dict:
            raise RuntimeFault('bridge-wire-message')
        if self._session is None:
            if set(message) != {'type', 'version'} or message['type'] != 'hello' or type(message['version']) is not int or message['version'] != 1:
                raise RuntimeFault('bridge-wire-hello')
            hello = self._bridge.connect(self._origin)
            self._session = hello['session']
            return dict(hello, type='hello')
        if set(message) not in ({'type', 'session'}, {'type', 'session', 'id', 'status', 'tab_id'}):
            raise RuntimeFault('bridge-wire-message')
        if type(message['session']) is not str or message['session'] != self._session:
            raise RuntimeFault('bridge-session')
        payload = {key:value for key,value in message.items() if key != 'session'}
        result = self._bridge.exchange(self._session, payload)
        if payload['type'] == 'poll':
            return dict(result, session=self._session)
        return {'type':'receipt', 'session':self._session, 'id':result['id'], 'status':result['status']}


def serve(connection, reader, writer):
    """Injected binary streams only. Caller owns stream deadline/process lifecycle.

    No exception text is sent to the client. Do not install as a native host until
    paired broker integration, timeout and dedicated executable identity exist.
    """
    try:
        while True:
            message = read_frame(reader)
            if message is None:
                return
            frame = encode_frame(connection.handle(message))
            # Binary streams can short-write; never silently publish a partial frame.
            offset = 0
            while offset < len(frame):
                count = writer.write(frame[offset:])
                if type(count) is not int or count <= 0 or count > len(frame) - offset:
                    raise RuntimeFault('bridge-write')
                offset += count
            writer.flush()
    finally:
        connection.close()

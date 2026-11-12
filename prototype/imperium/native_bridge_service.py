"""Paired local Unix-socket broker. No Chrome registration or account access.

The ephemeral private directory and token separate this transport from web UI
bootstrap tokens. They are NOT containment against other code as the same user.
Origin is a native-host assertion, not an independently authenticated OS identity.
"""
import hmac
import secrets
import socket
import tempfile
import threading
import time
from pathlib import Path

from .browser_bridge import BrowserBridge, encode_frame, read_frame
from .browser_bridge_wire import NativeConnection
from .selection_wire import SelectionConnection
from .runtime import RuntimeFault

FRAME_SECONDS = 5


class SocketFrames:
    def __init__(self, stream, seconds=FRAME_SECONDS):
        self.stream = stream
        self.seconds = seconds
        self.deadline = 0

    def read(self, size):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeFault('native-frame-timeout')
        self.stream.settimeout(remaining)
        return self.stream.recv(size)

    def receive(self):
        self.deadline = time.monotonic() + self.seconds
        return read_frame(self)

    def send(self, message):
        self.stream.settimeout(self.seconds)
        self.stream.sendall(encode_frame(message))


class NativeService:
    def __init__(self, extension_id, frame_seconds=FRAME_SECONDS, selection_receiver=None):
        self.bridge = BrowserBridge(extension_id)
        self._selection_receiver = selection_receiver
        self._token = secrets.token_hex(32)
        self._temporary = tempfile.TemporaryDirectory(prefix='imperium-native-', dir='/tmp')
        self.path = str(Path(self._temporary.name) / 'broker.sock')
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._clients = set()
        self._threads = []
        self._slots = threading.BoundedSemaphore(2)
        self._seconds = frame_seconds
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self._socket.bind(self.path)
            Path(self.path).chmod(0o600)
            self._socket.listen(2)
            self._socket.settimeout(0.1)
        except BaseException:
            self._socket.close()
            self._temporary.cleanup()
            raise
        self._acceptor = threading.Thread(target=self._accept, daemon=True)
        self._acceptor.start()

    def configuration(self):
        # For a future reviewed native launcher only; never serve via public HTML.
        return {'socket':self.path, 'token':self._token, 'origin':self.bridge.origin}

    def _accept(self):
        while not self._stop.is_set():
            try:
                client, _ = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            if not self._slots.acquire(blocking=False):
                client.close()
                continue
            with self._lock:
                if self._stop.is_set():
                    client.close()
                    self._slots.release()
                    return
                self._clients.add(client)
                self._threads = [thread for thread in self._threads if thread.is_alive()]
                worker = threading.Thread(target=self._handle, args=(client,), daemon=True)
                self._threads.append(worker)
            worker.start()

    def _handle(self, client):
        wire = None
        try:
            frames = SocketFrames(client, self._seconds)
            pair = frames.receive()
            if type(pair) is not dict or set(pair) != {'type', 'token', 'origin'} or pair['type'] != 'pair':
                return
            if type(pair['token']) is not str or type(pair['origin']) is not str:
                return
            if pair['origin'] != self.bridge.origin or not hmac.compare_digest(pair['token'], self._token):
                return
            frames.send({'type':'paired'})
            while not self._stop.is_set():
                message = frames.receive()
                if message is None:
                    return
                if wire is None:
                    if (type(message) is dict and message.get('type') == 'selection-hello'
                            and self._selection_receiver is not None):
                        wire = SelectionConnection(self._selection_receiver, self.bridge.origin)
                    else:
                        wire = NativeConnection(self.bridge, self.bridge.origin)
                frames.send(wire.handle(message))
        except Exception:
            # No provider, source, OS exception text or traceback sent/logged.
            pass
        finally:
            if wire is not None:
                wire.close()
            client.close()
            with self._lock:
                self._clients.discard(client)
            self._slots.release()

    def close(self):
        with self._lock:
            if self._stop.is_set():
                return
            self._stop.set()
            clients = list(self._clients)
        self.bridge.cancel(close=True)
        if self._selection_receiver is not None:
            self._selection_receiver.close()
        self._socket.close()
        for client in clients:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self._acceptor.join(1)
        for worker in self._threads:
            worker.join(1)
        self._temporary.cleanup()


class NativeClient:
    """Host-side local client. No automatic reconnect or replay after I/O loss."""
    def __init__(self, configuration, origin):
        self._socket = None
        self._frames = None
        if type(configuration) is not dict or set(configuration) != {'socket', 'token', 'origin'}:
            raise RuntimeFault('native-configuration')
        if any(type(configuration[k]) is not str for k in configuration):
            raise RuntimeFault('native-configuration')
        if type(origin) is not str or origin != configuration['origin']:
            raise RuntimeFault('native-origin')
        stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            stream.settimeout(FRAME_SECONDS)
            stream.connect(configuration['socket'])
            frames = SocketFrames(stream)
            frames.send({'type':'pair','token':configuration['token'],'origin':origin})
            if frames.receive() != {'type':'paired'}:
                raise RuntimeFault('native-pair')
        except Exception:
            stream.close()
            raise RuntimeFault('native-pair') from None
        self._socket, self._frames = stream, frames

    def exchange(self, message):
        if self._socket is None:
            raise RuntimeFault('native-disconnected')
        try:
            self._frames.send(message)
            reply = self._frames.receive()
            if reply is None:
                raise RuntimeFault('native-disconnected')
            return reply
        except Exception:
            self.close()
            raise RuntimeFault('native-disconnected') from None

    def close(self):
        if self._socket is not None:
            stream = self._socket
            self._socket = self._frames = None
            try:
                stream.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            stream.close()

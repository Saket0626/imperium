"""A loopback media listener paired with one Bandwidth Voice callback account."""

from contextlib import suppress
import socket
from threading import Condition, Thread

from .bandwidth_media import MEDIA_PATH, BandwidthMediaError
from .bandwidth_speech_host import BandwidthSpeechHost, _listen_loopback
from .contracts import Evidence, ProviderError


class BandwidthStreamIngress:
    """Give one authorized call at a time access to the local speech runtime."""

    def __init__(self, runtime, port, *, decoder, synthesize, keypad_stop=False):
        self.runtime, self.decoder, self.synthesize = runtime, decoder, synthesize
        self.port = port
        self._keypad_stop = keypad_stop
        self._condition = Condition()
        self._current: BandwidthSpeechHost | None = None
        self._admitted = None
        self._handling = False
        self._stopping = False
        self._sockets: set[socket.socket] = set()

    def __enter__(self):
        with self._condition:
            if hasattr(self, "_server"):
                raise RuntimeError("bandwidth-media-listener-already-started")
            self._server = _listen_loopback(self._handle, self._upgrade, self.port)
            accept = self._server.handler

            def bounded(conn, address):
                with self._condition:
                    if self._stopping or len(self._sockets) >= 4:
                        conn.close()
                        return
                    self._sockets.add(conn)
                try:
                    accept(conn, address)
                finally:
                    with self._condition:
                        self._sockets.discard(conn)
                        self._condition.notify_all()

            self._server.handler = bounded
            self.port = self._server.socket.getsockname()[1]
            self._thread = Thread(
                target=self._server.serve_forever, name="vance-bandwidth-media", daemon=True
            )
            try:
                self._thread.start()
            except BaseException:
                self._server.shutdown()
                raise
            return self

    def __exit__(self, *_):
        with self._condition:
            self._stopping = True
            connections = tuple(self._sockets)
        self._server.shutdown()
        for conn in connections:
            with suppress(OSError):
                conn.shutdown(socket.SHUT_RDWR)
            conn.close()
        self._thread.join(4)
        with self._condition:
            drained = self._condition.wait_for(lambda: not self._sockets, timeout=5)
            self._current = self._admitted = None
        if self._thread.is_alive() or not drained:
            raise RuntimeError("bandwidth-media-listener-did-not-drain")

    def answer(self, call_id):
        """Select streaming only after the dedicated signed callback verifies its PIN."""
        with self._condition:
            if self._stopping or not hasattr(self, "_server"):
                return self.runtime.adapter._hangup()
            host = self._current
            if host is not None and not self._handling and (host.offer.expired() or not host.offer.live()):
                self._current = self._admitted = host = None
            if host is not None and host.offer.call_id != call_id:
                self.runtime.adapter.close_call(call_id)
                return self.runtime.adapter._hangup("I'm handling another call.")
            try:
                if host is None:
                    host = BandwidthSpeechHost(
                        self.runtime,
                        call_id,
                        decoder=self.decoder,
                        synthesize=self.synthesize,
                        keypad_stop=self._keypad_stop,
                    )
                    self._current = host
                return host.offer.bxml(wait_if_claimed=True)
            except (BandwidthMediaError, ProviderError):
                self.runtime.adapter.close_call(call_id)
                return self.runtime.adapter._hangup("I couldn't open the audio stream.")

    def request_keypad_stop(self, call_id, offer_id, created):
        with self._condition:
            host = self._current
            if (
                not self._stopping
                and self._handling
                and host is not None
                and host.offer.call_id == call_id
                and host.offer.path == MEDIA_PATH + offer_id
            ):
                host.request_keypad_stop(created)

    def _upgrade(self, connection, request):
        with self._condition:
            host = self._current
            if self._stopping or host is None or request.path != host.offer.path:
                return connection.respond(404, "Not Found")
            result = host._upgrade(connection, request)
            if result is None:
                self._admitted = connection
            return result

    def _handle(self, connection):
        with self._condition:
            host = self._current
            if self._stopping or connection is not self._admitted or host is None:
                return
            self._admitted = None
            self._handling = True
        try:
            host._serve(connection)
            report = host.report
            if report is None:
                return
            self.runtime.record_status(
                Evidence(
                    "bandwidth",
                    "voice.media",
                    report["native_stream_id"] or host.offer.call_id,
                    self.runtime.adapter._timestamp(),
                    {
                        "status": "media-socket-ended",
                        "source": "local-socket",
                        "call_id": host.offer.call_id,
                        "outcome": report["outcome"],
                        "media_frames": report["media_frames"],
                        "turns": report["turns"],
                        **(
                            {"keypad_stops": report["clear_reasons"].get("keypad-stop", 0)}
                            if self._keypad_stop
                            else {}
                        ),
                        "conversation_verified": False,
                    },
                )
            )
        finally:
            with self._condition:
                self._current = None
                self._handling = False

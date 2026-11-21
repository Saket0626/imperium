"""The chat client can use the owned model without its native slot-management key."""

import hmac
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import select
import socket
import threading

from .reasoning import _local_context_limited, _NATIVE_CONTEXT_LIMIT


_READ_ROUTES = {"/health", "/v1/models", "/slots"}
_CHAT = "/v1/chat/completions"
_CHAT_LIMIT = 262144
_READ_LIMIT = 16384


class ModelGateway(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    allow_reuse_port = False

    def __init__(self, port, client_key, native_key, alias):
        self.client_auth = ("Bearer " + client_key).encode("ascii")
        self.native_auth = "Bearer " + native_key
        self.alias = alias
        self.native_port = None
        self.cache_state = "unavailable"
        self.requests_in_flight = threading.BoundedSemaphore(8)
        super().__init__(("127.0.0.1", port), _Request)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def process_request(self, request, client_address):
        if not self.requests_in_flight.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.requests_in_flight.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.requests_in_flight.release()


class _Request(BaseHTTPRequestHandler):
    server: ModelGateway

    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, *_):
        return

    def _authorized(self):
        values = self.headers.get_all("Authorization", [])
        return len(values) == 1 and hmac.compare_digest(values[0].encode("latin-1"), self.server.client_auth)

    def _json(self, status, value):
        body = json.dumps(value, separators=(",", ":")).encode("utf-8")
        try:
            self.send_response_only(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def do_GET(self):
        if not self._authorized():
            return self._json(401, {"error": "unauthorized"})
        if self.path not in _READ_ROUTES:
            return self._json(404, {"error": "route-unavailable"})
        if self.server.native_port is None:
            return self._json(503, {"error": "starting"})
        upstream = http.client.HTTPConnection("127.0.0.1", self.server.native_port, timeout=0.4)
        try:
            upstream.request("GET", self.path, headers={"Authorization": self.server.native_auth})
            with upstream.getresponse() as response:
                if response.status != 200:
                    return self._json(503, {"error": "model-unavailable"})
                body = response.read(_READ_LIMIT + 1)
            if len(body) > _READ_LIMIT:
                raise ValueError("model-response-limit")
            value = json.loads(body)
            if self.path == "/health" and isinstance(value, dict) and value.get("status") == "ok":
                return self._json(200, {"status": "ok", "startup_cache": self.server.cache_state})
            if self.path == "/v1/models" and isinstance(value, dict):
                models = value.get("data")
                if isinstance(models, list) and any(
                    isinstance(model, dict) and model.get("id") == self.server.alias for model in models
                ):
                    return self._json(200, {"data": [{"id": self.server.alias}]})
            if self.path == "/slots" and isinstance(value, list) and len(value) == 1:
                slot = value[0]
                if isinstance(slot, dict) and type(slot.get("is_processing")) is bool:
                    return self._json(200, [{"is_processing": slot["is_processing"]}])
            self._json(502, {"error": "model-response-invalid"})
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            self._json(503, {"error": "model-unavailable"})
        finally:
            upstream.close()

    def do_POST(self):
        if not self._authorized():
            return self._json(401, {"error": "unauthorized"})
        if self.path != _CHAT:
            return self._json(404, {"error": "route-unavailable"})
        if self.server.native_port is None:
            return self._json(503, {"error": "starting"})
        lengths = self.headers.get_all("Content-Length", [])
        if (
            len(lengths) != 1
            or not re.fullmatch(r"[1-9][0-9]{0,5}", lengths[0])
            or int(lengths[0]) > _CHAT_LIMIT
            or self.headers.get_all("Transfer-Encoding")
        ):
            return self._json(400, {"error": "invalid-request-body"})
        try:
            body = self.rfile.read(int(lengths[0]))
        except OSError:
            return
        if len(body) == int(lengths[0]):
            # Completing the framed read lets the client receive the rejection before socket close.
            if self.headers.get_content_type() != "application/json":
                return self._json(400, {"error": "invalid-request-body"})
            self._forward_chat(body)

    def _stop_on_client_disconnect(self, transport, finished):
        # A request has exactly one body and one response. Extra input also
        # retires the request, including while native inference is in prefill.
        while not finished.is_set():
            try:
                if not select.select([self.connection], [], [], 0.05)[0]:
                    continue
                transport.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            break

    def _forward_chat(self, body):
        upstream = http.client.HTTPConnection("127.0.0.1", self.server.native_port, timeout=5)
        finished = threading.Event()
        watcher = None
        sent_headers = False
        try:
            upstream.connect()
            transport = upstream.sock
            transport.settimeout(175)
            watcher = threading.Thread(
                target=self._stop_on_client_disconnect, args=(transport, finished), daemon=True
            )
            watcher.start()
            upstream.request(
                "POST",
                _CHAT,
                body,
                headers={"Content-Type": "application/json", "Authorization": self.server.native_auth},
            )
            with upstream.getresponse() as response:
                if response.status != 200:
                    if _local_context_limited(response):
                        return self._json(400, {"error": _NATIVE_CONTEXT_LIMIT})
                    status = response.status if response.status in {429, 502, 503, 504} else 502
                    return self._json(status, {"error": "model-request-failed"})
                media = response.getheader("Content-Type", "").split(";", 1)[0].strip()
                if media not in {"text/event-stream", "application/json"}:
                    return self._json(502, {"error": "model-response-invalid"})
                sent_headers = True
                self.send_response_only(200)
                self.send_header("Content-Type", media)
                self.end_headers()
                total = 0
                while chunk := response.read1(4096):
                    total += len(chunk)
                    if total > _CHAT_LIMIT:
                        return
                    self.wfile.write(chunk)
        except (OSError, http.client.HTTPException):
            if not sent_headers:
                self._json(503, {"error": "model-unavailable"})
        finally:
            finished.set()
            upstream.close()
            if watcher is not None:
                watcher.join(0.2)

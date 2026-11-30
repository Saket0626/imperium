"""Private loopback preparation view for local Studio and voice trial."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
from pathlib import Path
import re
import secrets
import threading
from urllib.parse import urlsplit

PHASES = ("prepare", "model", "check", "audio", "ready")
STATIC = Path(__file__).with_name("flash_trial_startup.html")
SCRIPT = Path(__file__).with_name("flash_trial_startup.js")


class StartupProgress:
    """Only explicit authenticated preparation cancellation can set stop.

    This is not a provider API, remote service, conversation or work authority.
    The handoff is immutable; cancellation cannot act on the subsequent session.
    """
    def __init__(self, stop, *, variant="trial"):
        if variant not in ("trial", "studio", "offline"):
            raise ValueError("startup-variant")
        self.variant = variant
        self.stop = stop
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.phase = "prepare"
        self.target = None
        self.cancelled = False
        self.port = None

    def update(self, phase):
        with self.lock:
            if self.cancelled or self.stop.is_set():
                return False
            if phase not in PHASES[:-1] or self.phase not in PHASES[:-1]:
                raise ValueError("startup-phase")
            if PHASES.index(phase) < PHASES.index(self.phase):
                raise ValueError("startup-phase-order")
            self.phase = phase
            return True

    def handoff(self, url):
        parts = urlsplit(url)
        if (parts.scheme != "http" or parts.hostname != "127.0.0.1"
                or not parts.port or parts.port == self.port
                or parts.username is not None or parts.password is not None
                or parts.path != "/" or parts.query
                or not re.fullmatch(r"[A-Za-z0-9_-]{20,128}", parts.fragment)
                or parts.netloc != f"127.0.0.1:{parts.port}"):
            raise ValueError("startup-target")
        with self.lock:
            if self.cancelled or self.stop.is_set():
                return False
            if self.phase != "audio":
                raise ValueError("startup-handoff-order")
            self.target = url
            self.phase = "ready"
            return True

    def cancel(self):
        with self.lock:
            if self.phase == "ready":
                return False
            self.cancelled = True
            self.phase = "cancelled"
            self.stop.set()
            return True

    def snapshot(self):
        with self.lock:
            return {"phase": self.phase, "target": self.target if self.phase == "ready" else None}

    def page(self):
        html = STATIC.read_bytes()
        if self.variant == "trial":
            return html
        text = html.decode("utf8")
        intro = ("VANCE is preparing the local conversation model, sound engine and private Offline workspace. No connected service credentials are loaded in Offline mode."
                 if self.variant == "offline" else
                 "VANCE is checking the local conversation model, sound engine and private workspace. Preparing the workspace does not send work; connected actions require their own authority.")
        replacements = (
            ("<title>VANCE — Prepare voice trial</title>", "<title>VANCE — Prepare private Studio</title>"),
            ("<body><header>", f'<body data-mode="{self.variant}"><header>'),
            ("V<b>.</b> VANCE / TRIAL", "V<b>.</b> VANCE"),
            ("Experimental voice conversation", "Private Offline Studio" if self.variant == "offline" else "Private local Studio"),
            ("Getting your<br>voice ready<b>.</b>", "Getting your<br>assistant ready<b>.</b>"),
            ("VANCE is preparing its local conversation model and sound engine. No connected accounts or saved assistant settings are loaded.", intro),
            ("Verify model response", "Verify model readiness"),
            ("Prepare voice and microphone", "Prepare voice and workspace"),
        )
        for old, new in replacements:
            if text.count(old) != 1:
                raise ValueError("startup-template")
            text = text.replace(old, new, 1)
        return text.encode("utf8")

    @contextmanager
    def serve(self):
        progress = self
        html, script = self.page(), SCRIPT.read_bytes()

        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                self.request.settimeout(2)
                super().setup()

            def log_message(self, *_):
                # No bearer or request information is retained.
                return

            def valid_host(self):
                return (self.headers.get_all("Host") == [f"127.0.0.1:{progress.port}"]
                        and self.headers.get("Origin") in (None, f"http://127.0.0.1:{progress.port}")
                        and self.headers.get("Sec-Fetch-Site") in (None, "none", "same-origin"))

            def authenticated(self):
                keys = self.headers.get_all("X-Vance-Startup-Key") or []
                return (len(keys) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{43}", keys[0]) is not None
                        and hmac.compare_digest(keys[0], progress.token))

            def output(self, code, body, kind="text/plain; charset=utf-8"):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def status(self):
                self.output(200, json.dumps(progress.snapshot()).encode("utf8"), "application/json; charset=utf-8")

            def do_GET(self):
                if not self.valid_host():
                    self.output(403, b"Unavailable")
                elif self.path == "/":
                    self.output(200, html, "text/html; charset=utf-8")
                elif self.path == "/startup.js":
                    self.output(200, script, "text/javascript; charset=utf-8")
                elif self.path == "/status" and self.authenticated():
                    self.status()
                else:
                    self.output(404, b"Unavailable")

            def do_POST(self):
                if (not self.valid_host() or self.headers.get("Origin") != f"http://127.0.0.1:{progress.port}"
                        or self.path != "/cancel" or not self.authenticated()
                        or self.headers.get_all("Content-Length") != ["0"]
                        or self.headers.get("Transfer-Encoding")):
                    self.output(403, b"Unavailable")
                elif progress.cancel():
                    self.status()
                else:
                    self.output(409, b"Already ready")

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .1},
                                  name="flash-trial-preparation", daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{self.port}/#{self.token}"
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)
            if thread.is_alive():
                raise RuntimeError("startup-server-close")

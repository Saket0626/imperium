"""Pinned, publicly released Pocket stock voice embeddings; no cloning.

These are named upstream presets, not identities VANCE impersonates. Runtime
admission is local and hash-bound; a missing optional stock asset never causes
network access or a fallback to a user's arbitrary path/URL.
"""

from dataclasses import dataclass
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import secrets
import threading


REPOSITORY = "kyutai/pocket-tts-without-voice-cloning"
REVISION = "a3055dcb533cf2ec90458008a01e7cef550bae2a"
LICENSE = "CC-BY-4.0"
STOCK_DIRECTORY = "pocket-stock-voices-" + REVISION[:8]


@dataclass(frozen=True)
class StockVoice:
    id: str
    label: str
    filename: str
    size: int
    sha256: str

    @property
    def source(self):
        return f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/languages/english/embeddings/{self.filename}"


STOCK_VOICES = {
    voice.id: voice
    for voice in (
        StockVoice(
            "pocket-george",
            "George",
            "george.safetensors",
            5900088,
            "fc5ff4439cbbb532b69d2762524b55844e03352102f13376f2fa00443bc04090",
        ),
        StockVoice(
            "pocket-alba",
            "Alba",
            "alba.safetensors",
            6244152,
            "4206b7194018c7e345e5cfd99f147caad36285df858ea153d0188c40d9f261e5",
        ),
        StockVoice(
            "pocket-anna",
            "Anna",
            "anna.safetensors",
            7620408,
            "4f1a928fc92ae04367324cc5d880745c1e6680bd56bf99e5d26a1e80c2cff421",
        ),
        StockVoice(
            "pocket-marius",
            "Marius",
            "marius.safetensors",
            6244152,
            "6fd2496993221be51edc027820fa465b67221d7e369b8caeab40076040d561dd",
        ),
    )
}


def verified_asset(path: Path, voice: StockVoice, *, current=lambda: True):
    """No path from a user, model or provider response reaches this function."""
    try:
        if not path.is_file() or path.stat().st_size != voice.size:
            return False
        digest = sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                if not current():
                    return False
                digest.update(chunk)
        return current() and digest.hexdigest() == voice.sha256
    except OSError:
        return False


def installed_voices(private_directory: Path, george: Path, *, current=lambda: True):
    """Return only exact locally verified stock assets; no downloads."""
    root = private_directory / STOCK_DIRECTORY
    result = {}
    for voice_id, voice in STOCK_VOICES.items():
        path = george if voice_id == "pocket-george" else root / voice.filename
        if verified_asset(path, voice, current=current):
            result[voice_id] = path.resolve()
    return result


class StockVoiceBank:
    """Serve only hash-verified public embeddings to the owned loopback TTS.

    The pinned native server rejects local file overrides at /tts, but accepts
    an exact HTTP safetensors URL. The assets are neither user speech nor a
    model-selected URL. A fresh capability path is kept entirely server-side;
    no arbitrary filesystem access, remote URLs, or runtime downloads exist.
    """

    def __init__(self, assets: dict[str, Path]):
        self._assets: dict[str, bytes] = {}
        self._paths: dict[str, str] = {}
        self._served: dict[str, int] = {}
        self._count_lock = threading.Lock()
        for voice_id, path in assets.items():
            if voice_id not in STOCK_VOICES:
                raise ValueError("unknown-stock-voice")
            voice = STOCK_VOICES[voice_id]
            try:
                # Bound the read even if the file is replaced after discovery.
                with path.open("rb") as stream:
                    data = stream.read(voice.size + 1)
            except OSError:
                continue
            if len(data) != voice.size or sha256(data).hexdigest() != voice.sha256:
                continue
            route = f"/{secrets.token_urlsafe(32)}/{voice.filename}"
            self._assets[route] = data
            self._paths[voice_id] = route
            self._served[route] = 0
        self._server: HTTPServer | None = None
        self._worker: threading.Thread | None = None

    @property
    def available(self) -> tuple[str, ...]:
        return tuple(self._paths)

    def served_counts(self) -> dict[str, int]:
        """Local synthetic probe evidence only, no text or capability URLs."""
        with self._count_lock:
            return {voice_id: self._served[route] for voice_id, route in self._paths.items()}

    def __enter__(self):
        bank = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def setup(self):
                self.request.settimeout(2)
                super().setup()

            def do_GET(self):
                data = bank._assets.get(self.path)
                if (
                    data is None
                    or not isinstance(self.server, HTTPServer)
                    or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
                    or self.headers.get("Range") is not None
                ):
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                with bank._count_lock:
                    bank._served[self.path] += 1

            def log_message(self, *_args):
                # Capability routes and requests are not written to logs.
                return

        class QuietServer(HTTPServer):
            def handle_error(self, _request, _client_address):
                # An aborted local render is expected; never log request data.
                return

        if self._server is not None:
            raise RuntimeError("stock-voice-bank-already-started")
        self._server = QuietServer(("127.0.0.1", 0), Handler)
        self._worker = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.05},
            name="vance-public-stock-voices",
            daemon=True,
        )
        try:
            self._worker.start()
        except RuntimeError:
            self._server.server_close()
            self._server = None
            self._worker = None
            raise
        return self

    def url_for(self, voice_id: str) -> str:
        if self._server is None or voice_id not in self._paths:
            raise ValueError("stock-voice-unavailable")
        return f"http://127.0.0.1:{self._server.server_port}{self._paths[voice_id]}"

    def __exit__(self, *_args):
        server, worker = self._server, self._worker
        self._server = None
        self._worker = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if worker is not None:
            worker.join(3)
        self._assets.clear()
        self._paths.clear()
        self._served.clear()

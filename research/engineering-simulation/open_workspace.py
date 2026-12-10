"""Launch the local VANCE engineering workspace. Uses the Python standard library."""

import argparse
from functools import partial
from http.client import HTTPConnection, HTTPException
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import webbrowser

from catalog import SelectedInput, resolve

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "workspace"
GEARING = ROOT.parent / "spatial-hand/spatial-A5/runtime/handlab/gearing.mjs"


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "text/javascript",
        ".wasm": "application/wasm",
    }

    def log_message(self, *args):
        pass

    def list_directory(self, path):
        self.send_error(404)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(self), microphone=(), xr-spatial-tracking=(self)")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; connect-src 'self'; img-src 'self' data:; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'",
        )
        super().end_headers()

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(403)
            return
        url = urlsplit(self.path)
        if url.path == "/locate-events":
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                return self.send_error(403)
            return self.locate_events()
        if url.path == "/gearing.mjs":
            return self.reply(GEARING.read_bytes(), "text/javascript")
        if url.path != "/reference":
            return super().do_GET()
        try:
            fields = parse_qs(url.query, strict_parsing=True, max_num_fields=1)
            (value,) = fields["sun_rpm"]
            rpm = float(value)
            _, receipt = resolve({"route": "a5", "sun_rpm": rpm}, SelectedInput("a5", rpm))
            if receipt is None:
                raise ValueError()
        except (ValueError, KeyError):
            return self.send_error(400, "Enter a finite sun speed from -600 to 600 rpm")
        return self.reply(json.dumps(receipt, allow_nan=False).encode(), "application/json")

    def locate_events(self):
        # A fixed loopback upstream keeps the browser's same-origin policy intact.
        upstream = HTTPConnection("127.0.0.1", self.server.locate_port, timeout=2)
        started = False
        try:
            upstream.request("GET", "/events")
            stream = upstream.getresponse()
            if stream.status != 200 or stream.headers.get_content_type() != "text/event-stream":
                return self.send_error(503, "Locate bridge unavailable")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            started = True
            while line := stream.readline(16385):
                if len(line) > 16384:
                    break
                self.wfile.write(line)
                if line == b"\n":
                    self.wfile.flush()
        except (OSError, HTTPException):
            if not started:
                self.send_error(503, "Start the local Locate bridge")
        finally:
            upstream.close()

    def reply(self, data, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def server(port=0, *, locate_port=8789):
    http = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(WEB)))
    http.locate_port = locate_port
    return http


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=0)
    cli.add_argument("--no-browser", action="store_true")
    args = cli.parse_args()
    with server(args.port) as http:
        address = f"http://127.0.0.1:{http.server_port}/"
        print(address, flush=True)
        if not args.no_browser:
            webbrowser.open(address)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass

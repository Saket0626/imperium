"""Serve a private webcam workbench trial and collect numeric traces on loopback."""

import argparse
from functools import partial
from http.server import ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
import secrets
from threading import Lock
import webbrowser

from open_workspace import Handler, ROOT, WEB


class TrialHandler(Handler):
    def do_POST(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (
            self.path != "/gesture-trace"
            or self.headers.get("Host") != host
            or self.headers.get("Origin") != f"http://{host}"
            or self.headers.get("X-Trial") != self.server.token
        ):
            return self.send_error(403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 64000:
                raise ValueError()
            batch = json.loads(self.rfile.read(size))
            run, seq, rows = batch["run"], batch["seq"], batch["rows"]
            if (
                not re.fullmatch("[0-9a-f]{32}", run)
                or type(seq) is not int
                or not 0 <= seq < 1000
                or not 1 <= len(rows) <= 200
            ):
                raise ValueError()
            for row in rows:
                if (
                    not isinstance(row, list)
                    or not row
                    or type(row[0]) is not int
                    or len(row) != {0: 3, 1: 21, 2: 12, 3: 2, 4: 3}.get(row[0])
                    or not all(type(n) in (int, float) and math.isfinite(n) for n in row)
                ):
                    raise ValueError()
        except (KeyError, ValueError, TypeError, OverflowError):
            return self.send_error(400)
        with self.server.write_lock:
            last = self.server.sequence.get(run, -1)
            if seq > last + 1:
                return self.send_error(409)
            if seq == last + 1:
                path = self.server.directory / f"{run}.jsonl"
                with path.open("x" if seq == 0 else "a", encoding="utf-8") as file:
                    file.write("".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows))
                self.server.sequence[run] = seq
        self.reply(b"{}", "application/json")


def trial_server(directory, port=0):
    directory.mkdir(parents=True, exist_ok=True)
    http = ThreadingHTTPServer(("127.0.0.1", port), partial(TrialHandler, directory=str(WEB)))
    http.directory = directory
    http.token = secrets.token_hex(16)
    http.write_lock = Lock()
    http.sequence = {}
    return http


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT.parents[1] / ".vance" / "live-hand")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--cycle", action="store_true", help="Guide three rounds over two minutes")
    options = parser.parse_args()
    with trial_server(options.directory) as http:
        protocol = "&cycle=1" if options.cycle else ""
        address = f"http://127.0.0.1:{http.server_port}/?trial={http.token}{protocol}#aircraft"
        print(address, flush=True)
        if not options.no_browser:
            webbrowser.open(address)
        http.serve_forever()

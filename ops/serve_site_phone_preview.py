"""Loopback-only read target for an independently provisioned HTTPS preview origin."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import time
from wsgiref.simple_server import make_server, WSGIRequestHandler

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototype"))
from imperium.pilot.site_phone import Reader, origin


class ReadOnlyProjects:
    clock = staticmethod(time.time)

    def __init__(self, path):
        self.uri = path.resolve(strict=True).as_uri() + "?mode=ro"

    def read_db(self):
        db = sqlite3.connect(self.uri, uri=True, timeout=2)
        db.row_factory = sqlite3.Row
        return closing(db)


class QuietRequest(WSGIRequestHandler):
    def log_message(self, *args):
        pass  # Preview URLs carry short-lived access. Keep them out of access logs.


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--database", type=Path, required=True)
    cli.add_argument("--port", type=int, default=8789)
    args = cli.parse_args()
    if not origin():
        cli.error("Set VANCE_SITE_PREVIEW_ORIGIN to the dedicated HTTPS preview origin.")
    with make_server(
        "127.0.0.1", args.port, Reader(ReadOnlyProjects(args.database)), handler_class=QuietRequest
    ) as server:
        server.serve_forever()

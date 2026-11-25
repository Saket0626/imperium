"""The voice lab serves only explicit local assets, including binary artwork."""

import unittest
from http import HTTPStatus
from types import SimpleNamespace

from websockets.datastructures import Headers
from websockets.http11 import Response

from vance_native_voice_lab import ASSETS, static


class StaticConnection:
    def respond(self, status, text):
        body = text.encode("utf-8")
        return Response(
            status.value,
            status.phrase,
            Headers(
                [
                    ("Content-Type", "text/plain; charset=utf-8"),
                    ("Content-Length", str(len(body))),
                ]
            ),
            body,
        )


class LabAssetTests(unittest.TestCase):
    def request(self, path):
        return static("http://127.0.0.1:8000", StaticConnection(), SimpleNamespace(path=path))

    def test_allowlisted_resources_are_byte_exact(self):
        for route, (content_type, path) in ASSETS.items():
            with self.subTest(route=route):
                result = self.request(route)
                self.assertEqual(result.status_code, HTTPStatus.OK)
                self.assertEqual(result.body, path.read_bytes())
                self.assertEqual(result.headers["Content-Type"], content_type)
                self.assertEqual(result.headers["Content-Length"], str(len(result.body)))
                self.assertEqual(result.headers["Cache-Control"], "no-store")
                self.assertIn("default-src 'self'", result.headers["Content-Security-Policy"])

    def test_unlisted_paths_stay_closed(self):
        for path in ("/assets/OFL-IBM-Plex-Sans.txt", "/assets/../voice.js", "/.env"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path).status_code, HTTPStatus.NOT_FOUND)
        self.assertIsNone(self.request("/session"))


if __name__ == "__main__":
    unittest.main()

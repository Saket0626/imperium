"""The tunnel target cannot expose runtime health, voice or management."""

from http.client import HTTPConnection
import socket
import threading
from types import SimpleNamespace
import unittest

from imperium.pilot.lifecycle import run_web
from imperium.pilot.service import WebhookIngress


class IngressTests(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def authenticated_route(environ, respond):
            self.calls.append(environ["PATH_INFO"])
            respond("403 Forbidden", [("Content-Length", "0")])
            return []

        self.application = WebhookIngress(
            SimpleNamespace(routes={"/sms/owner/bandwidth": authenticated_route})
        )

    def test_only_exact_post_without_mount_or_query_reaches_authentication(self):
        for path, method, query, mount, expected in (
            ("/sms/owner/bandwidth", "POST", "", "", "403"),
            ("/sms/other/bandwidth", "POST", "", "", "404"),
            ("/sms/owner/bandwidth/", "POST", "", "", "404"),
            ("/sms/owner/bandwidth", "GET", "", "", "404"),
            ("/sms/owner/bandwidth", "POST", "key=secret", "", "404"),
            ("/sms/owner/bandwidth", "POST", "", "/mounted", "404"),
            ("/health", "GET", "", "", "404"),
            ("/voice/owner/inbound", "POST", "", "", "404"),
            ("/status", "GET", "", "", "404"),
            ("/v1/chat/completions", "POST", "", "", "404"),
        ):
            with self.subTest(path=path, method=method, query=query, mount=mount):
                result = []
                self.application(
                    {
                        "PATH_INFO": path,
                        "REQUEST_METHOD": method,
                        "QUERY_STRING": query,
                        "SCRIPT_NAME": mount,
                    },
                    lambda status, headers: result.append(status),
                )
                self.assertTrue(result[0].startswith(expected))
        self.assertEqual(self.calls, ["/sms/owner/bandwidth"])

    def test_real_loopback_http_keeps_health_private_and_authentication_active(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        stop = threading.Event()
        server = threading.Thread(target=run_web, args=(self.application, "127.0.0.1", port, stop))
        server.start()
        try:
            for _ in range(100):
                try:
                    connection = HTTPConnection("127.0.0.1", port, timeout=1)
                    connection.request("GET", "/health")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 404)
                    response.read()
                    connection.close()
                    break
                except ConnectionRefusedError:
                    stop.wait(0.02)
            else:
                self.fail("ingress did not start")
            connection = HTTPConnection("127.0.0.1", port, timeout=1)
            connection.request("POST", "/sms/owner/bandwidth", body=b"[]")
            response = connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
            connection.close()
        finally:
            stop.set()
            server.join(5)
        self.assertFalse(server.is_alive())


if __name__ == "__main__":
    unittest.main()

"""A fixture stream on 127.0.0.1 exercises capture without a board or radio."""
import http.server
import json
import pathlib
import tempfile
import threading
import time
import unittest
from capture_radio import capture


class Stream(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/events":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        payload = {"version": 1, "source": "ble", "sentEpochMs": time.time_ns() // 1000000,
                   "bridgeId": "test-bridge", "roles": {"thumb": {"state": "waiting"},
                                                        "index": {"state": "waiting"}, "middle": {}}}
        self.wfile.write(("data: " + json.dumps(payload) + "\n\n").encode())

    def log_message(self, *args):
        pass


class CaptureTest(unittest.TestCase):
    def test_sse_project_and_eof(self):
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stream) as server, tempfile.TemporaryDirectory() as folder:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                file = pathlib.Path(folder) / "radio.jsonl"
                capture(file, 2, server.server_port)
                rows = [json.loads(line) for line in file.read_text().splitlines()]
                self.assertEqual([r["kind"] for r in rows], ["header", "snapshot", "end"])
                self.assertEqual(set(rows[1]["roles"]), {"index", "thumb"})
                self.assertEqual(rows[-1]["reason"], "bridge_eof")
                self.assertLessEqual(rows[0]["host_monotonic_ns"], rows[1]["host_monotonic_ns"])
                with self.assertRaises(FileExistsError):
                    capture(file, 2, server.server_port)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()

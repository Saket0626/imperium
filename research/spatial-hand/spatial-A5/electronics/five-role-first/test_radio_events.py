"""Exercise the event stream over a real loopback connection, without a radio."""
import asyncio
import json
import unittest
from finger_radio import Bridge

class RadioEvents(unittest.IsolatedAsyncioTestCase):
    async def test_notify_and_heartbeat(self):
        bridge = Bridge()
        server = await asyncio.start_server(bridge.http, "127.0.0.1", 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                writer.write(f"GET /events HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
                await writer.drain()
                header = await reader.readuntil(b"\r\n\r\n")
                self.assertIn(b"text/event-stream", header)
                async def next_snapshot():
                    data = await asyncio.wait_for(reader.readuntil(b"\n\n"), 0.6)
                    return json.loads(data.removeprefix(b"data: "))
                first = await next_snapshot()
                self.assertEqual(first["bridgeId"], bridge.bridge_id)
                self.assertEqual(len(first["roles"]), 5)
                bridge.radio = "notification"
                bridge.signal()
                self.assertEqual((await next_snapshot())["radio"], "notification")
                self.assertGreaterEqual((await next_snapshot())["sentEpochMs"], first["sentEpochMs"])
            finally:
                writer.close()
                await writer.wait_closed()

if __name__ == "__main__":
    unittest.main()

"""Record the existing local A5 bridge alongside the camera and foil-pad loggers."""
import argparse
import http.client
import json
import math
import time

ROLE_FIELDS = ("state", "identityVerified", "chipId", "biasReady", "sequence",
               "integrationEpoch", "session", "ageMs", "integratedDeg")


def capture(output, seconds, port=8789):
    if not math.isfinite(seconds) or not 0 < seconds <= 3600 or not 1 <= port <= 65535:
        raise ValueError("Use a duration in (0, 3600] seconds and a valid localhost port")
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", "/events")
        response = connection.getresponse()
        if response.status != 200 or response.getheader("Content-Type", "").split(";")[0] != "text/event-stream":
            raise ValueError("Expected the A5 bridge /events stream")
        with open(output, "x", encoding="utf-8") as stream:
            def put(kind, monotonic_ns, **values):
                stream.write(json.dumps(dict(kind=kind, host_monotonic_ns=monotonic_ns, **values),
                                        allow_nan=False, separators=(",", ":")) + "\n")
                stream.flush()
            start = time.monotonic_ns()
            put("header", start, mode="a5-radio", schema=1, clock="time.monotonic_ns")
            reason = "duration"
            try:
                while time.monotonic_ns() - start < seconds * 1e9:
                    line = response.readline(65536)
                    arrival, wall = time.monotonic_ns(), time.time_ns() // 1000000
                    if not line:
                        reason = "bridge_eof"
                        break
                    if len(line) == 65536:
                        raise ValueError("Oversized A5 event")
                    if not line.startswith(b"data:"):
                        continue
                    item = json.loads(line[5:])
                    if item.get("version") != 1 or item.get("source") != "ble":
                        raise ValueError("Unsupported event source")
                    roles = {role: {key: d[key] for key in ROLE_FIELDS if key in d}
                             for role in ("thumb", "index")
                             if isinstance(d := item.get("roles", {}).get(role), dict)}
                    put("snapshot", arrival, bridgeId=item["bridgeId"], roles=roles,
                        localSseDelayMs=wall - item["sentEpochMs"])
            except BaseException:
                reason = "capture_interrupted"
                raise
            finally:
                put("end", time.monotonic_ns(), reason=reason)
    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--seconds", required=True, type=float)
    parser.add_argument("--port", type=int, default=8789)
    args = parser.parse_args()
    try:
        capture(args.out, args.seconds, args.port)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Capture stopped: {exc}\n")

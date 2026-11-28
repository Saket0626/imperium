"""Exact NWS synthetic HTTP only; no live forecast or account."""

from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
import time
import unittest
from unittest.mock import patch

from imperium.pilot import nws_public_provider as nw, nws_public_plan as plan
from imperium.pilot.contracts import ProviderError


ARGS = {"latitude": "39.7456", "longitude": "-97.0892", "periods": 2}
POINT = "/points/39.7456,-97.0892"
GRID = "/gridpoints/TOP/31,80/forecast"
UA = "VANCE-Weather-Fixture/1.0"


class ForecastFixture(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.mono = 50.0
        self.authorized = True
        self.gate = nw.NwsRateGate(monotonic=lambda: self.mono, wall_clock=lambda: self.now)
        self.points = {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [-97.0892, 39.7456]},
            "properties": {
                "gridId": "TOP",
                "gridX": 31,
                "gridY": 80,
                "forecast": nw.OFFICIAL_ORIGIN + GRID,
                "forecastHourly": "https://fixture.invalid/not-followed",
                "relativeLocation": {"properties": {"city": "Not projected"}},
            },
        }
        iso = lambda stamp: datetime.fromtimestamp(stamp, timezone.utc).isoformat()  # noqa: E731
        self.periods = [
            {
                "number": i + 1,
                "name": f"Forecast period {i + 1}",
                "startTime": iso(self.now - 3600 + 43200 * i),
                "endTime": iso(self.now - 3600 + 43200 * (i + 1)),
                "isDaytime": i % 2 == 0,
                "temperature": 65 + i,
                "temperatureUnit": "F",
                "shortForecast": "Partly cloudy <literal>",
                "detailedForecast": "Private fixture omitted",
                "icon": "https://fixture.invalid/not-followed",
            }
            for i in range(4)
        ]
        self.forecast = {
            "type": "Feature",
            "properties": {
                "units": "us",
                "generatedAt": iso(self.now - 30),
                "updateTime": iso(self.now - 3600),
                "periods": self.periods,
            },
        }
        self.calls = []

    def admission(self, args=None, reviewed=True):
        return nw.admit(
            "a" * 32, 2, 7, ARGS if args is None else args, public_location_reviewed=reviewed, now=self.mono
        )

    def connector(self, admission=None):
        return nw.NwsForecastConnector(
            admission or self.admission(), UA, self.gate, clock=lambda: self.now, monotonic=lambda: self.mono
        )

    @contextmanager
    def server(self, *rows):
        fixture = self
        remaining = list(rows)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def date_time_string(self, timestamp=None):
                return formatdate(fixture.now if timestamp is None else timestamp, usegmt=True)

            def do_GET(self):
                fixture.calls.append(
                    (
                        self.path,
                        self.headers.get("User-Agent"),
                        self.headers.get("Authorization"),
                        self.headers.get("Cookie"),
                        self.headers.get("Accept"),
                    )
                )
                if not remaining:
                    self.send_error(500)
                    return
                value, status, headers, callback = remaining.pop(0)
                body = value if isinstance(value, bytes) else json.dumps(value).encode()
                self.send_response(status)
                actual = {
                    "Content-Type": "application/geo+json",
                    "Cache-Control": "public, max-age=300",
                    "Content-Length": str(len(body)),
                    **headers,
                }
                for key, val in actual.items():
                    if val is not None:
                        self.send_header(key, val)
                self.end_headers()
                if callback:
                    callback()
                try:
                    self.wfile.write(body)
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                    pass

        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        http.daemon_threads = True
        thread = Thread(target=lambda: http.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        try:
            with patch.object(nw, "API", f"http://127.0.0.1:{http.server_port}"):
                yield
        finally:
            http.shutdown()
            http.server_close()
            thread.join(2)
            self.assertFalse(thread.is_alive())

    def row(self, value, status=200, headers=None, callback=None):
        return value, status, headers or {}, callback

    def run_read(self, connector=None, args=None):
        return (connector or self.connector()).execute(
            nw.FORECAST_GET, args or ARGS, "fake-operation", lambda: self.authorized
        )

    def assert_code(self, code, callback):
        with self.assertRaises(ProviderError) as exc:
            callback()
        self.assertEqual(exc.exception.code, code)

    def test_exact_public_coordinates_two_gets_no_credentials_or_link_traversal(self):
        grant = self.admission()
        connector = self.connector(grant)
        with self.server(
            self.row(self.points, headers={"Set-Cookie": "fixture=discard"}),
            self.row(self.forecast, headers={"Age": "100"}),
        ):
            result = self.run_read(connector)
        self.assertEqual(
            self.calls,
            [(POINT, UA, None, None, "application/geo+json"), (GRID, UA, None, None, "application/geo+json")],
        )
        self.assertEqual(result.data["forecast"]["periods"][1]["temperature"], 66)
        self.assertEqual(result.data["forecast"]["omitted_periods"], 2)
        self.assertTrue(result.data["forecast"]["requested_count_available"])
        self.assertEqual(nw._time(result.data["fresh_until"]), self.now + 200)
        self.assertTrue(plan.receipt_matches(grant, ARGS, result))
        self.assertFalse(plan.receipt_matches(self.admission(), ARGS, result))
        display = nw.transient_display(nw.FORECAST_GET, ARGS, result, now=self.now)
        assert display is not None
        self.assertEqual(display["forecast"]["periods"][0]["short_forecast"], "Partly cloudy <literal>")
        self.assertNotIn("fixture.invalid", json.dumps(display))
        self.assertNotIn("Private fixture omitted", json.dumps(display))
        self.assertNotIn("Not projected", json.dumps(display))
        self.assertNotIn(grant.review_id, json.dumps(display))
        self.assertFalse(display["alerts_retrieved"])
        audit = nw.durable_audit_receipt(nw.FORECAST_GET, ARGS, result.as_dict())
        self.assertEqual(
            set(audit), {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"}
        )
        self.assertIsNone(nw.transient_display(nw.FORECAST_GET, ARGS, result, now=self.now + 200))
        self.assert_code("nws-review-consumed", lambda: self.run_read(self.connector(grant)))

    def test_partial_period_coverage_explicit(self):
        self.forecast["properties"]["periods"] = self.periods[:1]
        with self.server(self.row(self.points), self.row(self.forecast)):
            evidence = self.run_read()
        self.assertFalse(evidence.data["forecast"]["requested_count_available"])
        self.assertEqual(evidence.data["forecast"]["returned_periods"], 1)
        self.assertIsNotNone(nw.transient_display(nw.FORECAST_GET, ARGS, evidence, now=self.now))

    def test_coordinate_binary_representation_not_geocoding_tolerance(self):
        self.points["geometry"]["coordinates"][0] = -97.08920000000002
        with self.server(self.row(self.points), self.row(self.forecast)):
            self.assertEqual(self.run_read().data["longitude"], "-97.0892")
        self.mono += 6
        self.calls.clear()
        self.points["geometry"]["coordinates"][0] = -97.0892000001
        with self.server(self.row(self.points)):
            self.assert_code("nws-point-mismatch", self.run_read)
        self.assertEqual(len(self.calls), 1)

    def test_location_and_link_mismatch_before_second_get(self):
        for mutate, code in (
            (lambda v: v["geometry"]["coordinates"].__setitem__(0, -97.09), "nws-point-mismatch"),
            (
                lambda v: v["properties"].__setitem__("forecast", "https://evil.invalid" + GRID),
                "nws-grid-link-mismatch",
            ),
            (lambda v: v["properties"].__setitem__("gridX", True), "nws-response-invalid"),
        ):
            with self.subTest(code=code):
                self.mono += 6
                self.calls.clear()
                changed = deepcopy(self.points)
                mutate(changed)
                with self.server(self.row(changed)):
                    self.assert_code(code, self.run_read)
                self.assertEqual(len(self.calls), 1)

    def test_missing_review_bad_location_and_exact_literal_refusal(self):
        self.assert_code("nws-public-location-review-required", lambda: self.admission(reviewed=False))
        for args in (
            ARGS | {"latitude": "39.74561"},
            ARGS | {"longitude": "90/../../attack"},
            ARGS | {"periods": True},
            ARGS | {"latitude": "91"},
            ARGS | {"longitude": "-181"},
            ARGS | {"latitude": 39.7456},
            ARGS | {"city": "my city"},
        ):
            self.assert_code("invalid-arguments", lambda a=args: nw.canonical_arguments(nw.FORECAST_GET, a))
        self.assertIsNone(plan.exact_arguments("Weather at my location", nw.FORECAST_GET))
        self.assertIsNone(
            plan.exact_arguments(
                "Read NWS forecast for public coordinates 39.7456,-97.0892 for 2 periods and send it",
                nw.FORECAST_GET,
            )
        )
        literal = "Read NWS forecast for public coordinates 39.7456, -97.0892 for 2 periods"
        self.assertEqual(plan.exact_arguments(literal, nw.FORECAST_GET), ARGS)
        self.assertNotIn("39.7456", plan.mask_literals(literal))
        self.assert_code(
            "nws-location-not-reviewed", lambda: self.run_read(self.connector(), ARGS | {"longitude": "0"})
        )
        self.assert_code(
            "nws-app-user-agent-required",
            lambda: nw.NwsForecastConnector(self.admission(), "private@example.test", self.gate),
        )
        self.assertFalse(self.calls)

    def test_expiry_and_authorization_before_http(self):
        admission = self.admission()
        self.mono += 121
        self.assert_code("nws-read-deadline", lambda: self.run_read(self.connector(admission)))
        self.authorized = False
        self.assert_code("permission-revoked", self.run_read)
        self.assertFalse(self.calls)

    def test_revoke_between_and_during_gets(self):
        for which in (0, 1):
            self.mono += 6
            self.calls.clear()
            self.authorized = True

            def revoke():
                self.authorized = False

            rows = [self.row(self.points), self.row(self.forecast)]
            value, status, headers, _ = rows[which]
            rows[which] = self.row(value, status, headers, revoke)
            with self.server(*rows):
                self.assert_code("permission-revoked", self.run_read)
            self.assertEqual(len(self.calls), which + 1)

    def test_throttle_no_retry_and_local_backoff(self):
        with self.server(self.row({}, 429, {"Retry-After": "90"})):
            self.assert_code("nws-rate-limited", self.run_read)
            self.mono += 89
            self.assert_code("nws-local-rate-limited", self.run_read)
        self.assertEqual(len(self.calls), 1)
        self.mono += 1
        self.gate.reserve()
        self.mono += 6
        self.assert_code("nws-local-rate-limited", self.gate.reserve)
        self.gate.release()
        self.gate.reserve()
        self.gate.release()

    def test_headers_cache_and_no_stale_fallback(self):
        for headers, code in (
            ({"Age": "301"}, "nws-forecast-stale"),
            ({"Cache-Control": "public, max-age=0"}, "nws-forecast-stale"),
            ({"Cache-Control": None}, "nws-forecast-stale"),
            ({"Cache-Control": "no-cache, max-age=300"}, "nws-freshness-unavailable"),
            ({"Age": "bogus"}, "nws-freshness-unavailable"),
            ({"Expires": formatdate(self.now - 10, usegmt=True)}, "nws-forecast-stale"),
        ):
            self.mono += 6
            self.calls.clear()
            with self.server(self.row(self.points, headers=headers)):
                self.assert_code(code, self.run_read)
            self.assertEqual(len(self.calls), 1)

    def test_source_freshness_and_coverage_invalid(self):
        cases = [
            (
                lambda v: v["properties"].__setitem__("updateTime", "2000-01-01T00:00:00Z"),
                "nws-forecast-stale",
            ),
            (
                lambda v: v["properties"]["periods"][1].__setitem__(
                    "startTime", v["properties"]["periods"][0]["startTime"]
                ),
                "nws-period-coverage-invalid",
            ),
            (
                lambda v: v["properties"]["periods"][0].__setitem__("temperature", True),
                "nws-response-invalid",
            ),
            (
                lambda v: v["properties"]["periods"][0].__setitem__("temperatureUnit", {}),
                "nws-response-invalid",
            ),
        ]
        for mutate, code in cases:
            self.mono += 6
            self.calls.clear()
            changed = deepcopy(self.forecast)
            mutate(changed)
            with self.server(self.row(self.points), self.row(changed)):
                self.assert_code(code, self.run_read)
            self.assertEqual(len(self.calls), 2)

    def test_http_redirect_error_bounds_and_json_fail_closed(self):
        for row, code in (
            (self.row({}, 302, {"Location": "https://fixture.invalid"}), "nws-http-error"),
            (self.row({}, 404), "nws-location-unavailable"),
            (self.row(b"bad"), "nws-response-unavailable"),
            (self.row(b'{"type":1,"type":2}'), "nws-response-unavailable"),
            (self.row(b" " * (nw.MAX_RESPONSE + 1)), "nws-response-too-large"),
            (self.row({}, headers={"Content-Type": "text/html"}), "nws-response-invalid"),
        ):
            self.mono += 6
            self.calls.clear()
            with self.server(row):
                self.assert_code(code, self.run_read)
            self.assertEqual(len(self.calls), 1)

    def test_forged_receipt_wrong_scope_or_extra_metadata(self):
        with self.server(self.row(self.points), self.row(self.forecast)):
            result = self.run_read().as_dict()
        for mutate in (
            lambda v: v["data"].__setitem__("latitude", "0"),
            lambda v: v["data"].__setitem__("raw_provider", {}),
            lambda v: v["data"]["forecast"]["periods"][0].__setitem__("detailed_forecast", "should fail"),
            lambda v: v["data"]["forecast"].__setitem__("source_periods", 1),
            lambda v: v["data"].__setitem__("alerts_retrieved", True),
        ):
            forged = deepcopy(result)
            mutate(forged)
            self.assertIsNone(nw.transient_display(nw.FORECAST_GET, ARGS, forged, now=self.now))
            self.assertIsNone(nw.durable_audit_receipt(nw.FORECAST_GET, ARGS, forged))


if __name__ == "__main__":
    unittest.main()

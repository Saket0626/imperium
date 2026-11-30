"""Actual official SDK with a no-network fixture transport (private wheels)."""

import json
import logging
from pathlib import Path
import site
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import probe_microsoft_learn_mcp as probe


PRIVATE = probe.ROOT / ".vance/microsoft-learn-mcp-20261130"


@unittest.skipUnless((PRIVATE / "deps").is_dir(), "verified isolated SDK artifacts unavailable")
class SdkFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(PRIVATE / "deps"))
        probe.verified_dependencies(PRIVATE)
        site.addsitedir(str(PRIVATE / "deps"))

    def run_fixture(self, *, cookie=False, drift=False, redirect=False, optional=False):
        import anyio
        import httpx

        observed = []
        optional_schema = {"type": "object", "properties": {"query": {"type": "string"}}}

        async def mock(request):
            self.assertEqual(str(request.url), probe.ENDPOINT)
            self.assertNotIn("cookie", request.headers)
            self.assertNotIn("authorization", request.headers)
            value = json.loads(await request.aread())
            verb = value["method"]
            ident = value.get("id")
            observed.append(verb)
            headers = {}
            if verb == "initialize":
                if redirect:
                    return httpx.Response(302, headers={"Location": "https://unadmitted.example/mcp"})
                if cookie:
                    headers["Set-Cookie"] = "anonymous_fixture=not-retained; Path=/; Secure"
                result = {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {"listChanged": True}},
                    "serverInfo": {"name": "fixture", "version": "1"},
                }
            elif verb == "notifications/initialized":
                return httpx.Response(202)
            elif verb == "tools/list":
                props = {"query": {"type": "string"}}
                if drift:
                    props["other"] = {"type": "string"}
                result = {
                    "tools": [
                        {
                            "name": probe.ALLOWED_NAME,
                            "inputSchema": optional_schema
                            if optional
                            else {"type": "object", "properties": props, "required": ["query"]},
                            **(
                                {"annotations": {"readOnlyHint": True, "destructiveHint": False}}
                                if optional
                                else {}
                            ),
                        }
                    ]
                }
            elif verb == "tools/call":
                self.assertEqual(value["params"]["name"], probe.ALLOWED_NAME)
                self.assertEqual(value["params"]["arguments"], {"query": probe.QUERY})
                result = {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                [
                                    {
                                        "title": "GC fundamentals",
                                        "contentUrl": "https://learn.microsoft.com/en-us/dotnet/standard/garbage-collection/fundamentals",
                                        "content": "fixture only",
                                    }
                                ]
                            ),
                        }
                    ],
                    "isError": False,
                }
            else:
                raise AssertionError("unexpected fixture verb")
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": ident, "result": result}, headers=headers
            )

        async def run(directory, report):
            with (
                patch.object(httpx, "AsyncHTTPTransport", return_value=httpx.MockTransport(mock)),
                patch.object(probe, "OBSERVED_OPTIONAL_QUERY_SCHEMA", probe.digest(optional_schema)),
            ):
                await probe.probe(directory, report)

        report = {"wire": []}
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            if drift or redirect:
                with self.assertRaises(BaseExceptionGroup):
                    anyio.run(run, directory, report)
            else:
                anyio.run(run, directory, report)
            manifest = (directory / "manifest-observed.json").is_file()
        return report, observed, manifest

    def test_exact_sdk_with_and_without_discarded_anonymous_cookie(self):
        for cookie in (False, True):
            report, seen, manifest = self.run_fixture(cookie=cookie)
            self.assertTrue(report["complete"] and manifest)
            self.assertEqual(seen, ["initialize", "notifications/initialized", "tools/list", "tools/call"])
            self.assertEqual(report["wire"][0]["anonymous_set_cookie_discarded"], cookie)
            self.assertNotIn("not-retained", json.dumps(report))

    def test_pinned_optional_schema_still_requires_one_exact_query_on_wire(self):
        report, seen, manifest = self.run_fixture(optional=True, cookie=True)
        self.assertTrue(report["complete"] and manifest)
        self.assertEqual(seen, ["initialize", "notifications/initialized", "tools/list", "tools/call"])
        self.assertEqual(report["selected"]["admission"], "pinned-observed-optional-query")

    def test_drift_preserves_observed_manifest_without_search(self):
        report, seen, manifest = self.run_fixture(drift=True)
        self.assertTrue(manifest)
        self.assertFalse(report["selected"]["contract_admitted"])
        self.assertEqual(seen, ["initialize", "notifications/initialized", "tools/list"])

    def test_redirect_never_followed(self):
        report, seen, manifest = self.run_fixture(redirect=True)
        self.assertFalse(manifest)
        self.assertEqual(seen, ["initialize"])
        self.assertEqual(report["transport_block_reasons"], ["mcp-redirect-fenced"])


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    unittest.main()

"""Hume access probes neither transmit media nor expose private run metadata."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
import unittest
from unittest.mock import MagicMock, patch

import requests

from imperium.pilot.cli import main
from imperium.pilot.hume_readiness import inspect_access


EXPRESSION = "VANCE_HUME_EXPRESSION_API_KEY"
DECISIONS = "VANCE_HUME_AUDIO_DECISIONS_API_KEY"


def response(status, body=b'{"runs":[]}', content_type="application/json"):
    result = MagicMock()
    result.__enter__.return_value = result
    result.status_code = status
    result.headers = {"Content-Type": content_type}
    result.iter_content.return_value = iter((body,))
    return result


class HumeReadinessTests(unittest.TestCase):
    def test_missing_keys_take_no_network_or_database_path(self):
        with (
            patch.dict(os.environ, {"HUME_API_KEY": "legacy-or-unspecified"}, clear=True),
            patch("imperium.pilot.hume_readiness.requests.Session") as session,
            patch("imperium.pilot.cli.read_config") as config,
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(main(["hume-readiness", "--check-provider"]), 0)
        session.assert_not_called()
        config.assert_not_called()
        products = json.loads(output.getvalue())["products"]
        self.assertTrue(all(item["access"] == "not-configured" for item in products.values()))

    def test_default_checks_key_presence_and_format_only(self):
        with (
            patch.dict(os.environ, {EXPRESSION: "valid-fixture-key", DECISIONS: "bad\nkey"}, clear=True),
            patch("imperium.pilot.hume_readiness.requests.Session") as session,
        ):
            report = inspect_access()
        session.assert_not_called()
        self.assertEqual(report["products"]["expression_measurement"]["access"], "configured-unchecked")
        self.assertEqual(report["products"]["audio_decisions"]["access"], "invalid-key-format")
        self.assertNotIn("valid-fixture-key", json.dumps(report))

    def test_metadata_checks_keep_product_access_separate(self):
        first = response(200, b'{"runs":[{"run_id":"private-run-id","config":"private-config"}]}')
        second = response(402, b'{"detail":"private-provider-error"}')
        with (
            patch.dict(
                os.environ, {EXPRESSION: "expression-fixture", DECISIONS: "decisions-fixture"}, clear=True
            ),
            patch("imperium.pilot.hume_readiness.requests.Session") as session,
        ):
            client = session.return_value.__enter__.return_value
            client.get.side_effect = [first, second]
            report = inspect_access(check_provider=True)
        self.assertEqual(report["products"]["expression_measurement"]["access"], "run-list-verified")
        self.assertEqual(report["products"]["audio_decisions"]["access"], "payment-required")
        self.assertTrue(all(item["media_access"] == "unverified" for item in report["products"].values()))
        self.assertFalse(report["free_media_verified"])
        self.assertFalse(report["audio_transmitted"])
        for sensitive in (
            "expression-fixture",
            "decisions-fixture",
            "private-run-id",
            "private-provider-error",
        ):
            self.assertNotIn(sensitive, json.dumps(report))
        second.iter_content.assert_not_called()
        self.assertIs(client.trust_env, False)
        expected_paths = (
            ("/v1/expression/run", "expression-fixture"),
            ("/v0/decisions/run", "decisions-fixture"),
        )
        for inspected, (path, key) in zip(client.get.call_args_list, expected_paths, strict=True):
            self.assertEqual(inspected.args, ("https://api.cloud.hume.ai" + path,))
            self.assertEqual(
                inspected.kwargs,
                {
                    "headers": {"X-Hume-Api-Key": key, "Accept": "application/json"},
                    "params": {"page_size": 1},
                    "timeout": (3, 5),
                    "allow_redirects": False,
                    "stream": True,
                },
            )

    def test_rejections_and_non_metadata_responses_stay_unverified(self):
        for outcome, expected in (
            (response(401), "unauthorized"),
            (response(403), "forbidden"),
            (response(429), "rate-limited"),
            (response(503), "service-unavailable"),
            (response(302), "unexpected-response"),
            (response(200, b"<html>", "text/html"), "unexpected-response"),
            (response(200, b" " * 65537), "unexpected-response"),
            (response(200, b'{"wrong":[]}'), "unexpected-response"),
            (requests.Timeout("private transport address"), "transport-unavailable"),
        ):
            with (
                self.subTest(expected=expected),
                patch.dict(os.environ, {EXPRESSION: "expression-fixture"}, clear=True),
                patch("imperium.pilot.hume_readiness.requests.Session") as session,
            ):
                client = session.return_value.__enter__.return_value
                client.get.side_effect = [outcome]
                report = inspect_access(check_provider=True)
                self.assertEqual(report["products"]["expression_measurement"]["access"], expected)
                self.assertNotIn("private transport address", json.dumps(report))
                self.assertEqual(client.get.call_count, 1)

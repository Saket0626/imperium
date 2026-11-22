"""Scheduled public-source briefing tests with intercepted HTTPS and SMS."""

from datetime import datetime, timezone
from email.utils import format_datetime
import unittest
from unittest.mock import patch

import requests

from imperium.pilot.store import Store
import test_pilot_service as fixtures


FED = "https://www.federalreserve.gov/feeds/press_all.xml"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv"
RELEASE = "https://www.federalreserve.gov/newsevents/pressreleases/fixture.htm"
PROVIDERS = ["fed_releases", "treasury_yields"]


class Response:
    def __init__(self, body, content_type, status=200):
        self.body = body.encode()
        self.headers = {"Content-Type": content_type}
        self.status_code = status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def iter_content(self, size):
        for start in range(0, len(self.body), size):
            yield self.body[start : start + size]


def news(now, *, item_url=RELEASE):
    date = format_datetime(datetime.fromtimestamp(now, timezone.utc), usegmt=True)
    item = f"<item><title>Fixture policy announcement</title><link>{item_url}</link><pubDate>{date}</pubDate></item>"
    return Response(f"<rss version='2.0'><channel>{item}</channel></rss>", "text/xml")


class PublicBriefingTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PilotServiceTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.now = datetime(2026, 11, 22, 14, tzinfo=timezone.utc).timestamp()
        self.calls = []
        self.responses = {
            FED: news(self.fixture.now - 3600),
            FRED: Response(
                "observation_date,DGS2,DGS10\n2026-11-19,4.76,5.04\n2026-11-20,4.88,.\n2026-11-23,99,99\n",
                "application/csv",
            ),
        }
        self.on_get = None
        intercept = patch("requests.Session", return_value=self)
        intercept.start()
        self.addCleanup(intercept.stop)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def get(self, url, **kwargs):
        self.assertFalse(self.trust_env)
        self.assertEqual(
            kwargs,
            {
                "allow_redirects": False,
                "stream": True,
                "timeout": (4, 6),
                "params": {"id": "DGS2,DGS10"} if url == FRED else None,
            },
        )
        self.calls.append(url)
        if self.on_get:
            self.on_get(url)
        result = self.responses[url]
        if isinstance(result, Exception):
            raise result
        return result

    def configure(self, categories, providers=PROVIDERS):
        self.fixture.store.set_preferences(
            "owner", {"briefing_categories": categories, "briefing_public_sources": providers}
        )

    def generate(self, key):
        task = self.fixture.store.enqueue("owner", "briefing", {}, key)
        self.assertTrue(self.fixture.pilot.run_once())
        return self.fixture.store.task(task)

    def test_opted_in_briefing_saves_publication_and_observation_times(self):
        self.configure(["news", "markets"])
        task = self.generate("public-fixture")
        self.assertEqual(self.calls, [FED, FRED])
        self.assertEqual([source["source_url"] for source in task["result"]["sources"]], [FED, FRED])
        sources = task["result"]["sources"]
        self.assertEqual(sources[0]["records"][0]["link"], RELEASE)
        self.assertNotEqual(sources[0]["records"][0]["published_at"], sources[0]["retrieved_at"])
        self.fixture.store = Store(self.fixture.path, clock=self.fixture.clock)
        self.fixture.pilot = self.fixture.make_pilot(self.fixture.store)
        self.fixture.drain()
        [notice] = self.fixture.sends
        self.assertIn("Fixture policy announcement (2026-11-22)", notice["body"])
        self.assertIn("2-year Treasury 4.88% on 2026-11-20", notice["body"])
        self.assertIn("10-year Treasury 5.04% on 2026-11-19", notice["body"])
        self.assertNotIn("99%", notice["body"])
        self.assertEqual(self.calls, [FED, FRED])

    def test_public_source_requires_both_opt_in_and_selected_category(self):
        self.configure(["news"], [])
        self.generate("public-off")
        self.fixture.drain()
        self.assertEqual(self.calls, [])
        self.configure(["news"])
        self.generate("public-news-only")
        self.fixture.drain()
        self.assertEqual(self.calls, [FED])
        with self.assertRaisesRegex(ValueError, "invalid-briefing-public-sources"):
            self.configure(["news"], ["https://invalid.test/feed"])

    def test_public_briefing_fails_closed_on_external_links_and_stale_rates(self):
        self.responses[FED] = news(self.fixture.now - 3600, item_url="https://invalid.test/article")
        self.responses[FRED] = Response("observation_date,DGS2,DGS10\n2026-11-13,4.76,5.04\n", "text/csv")
        self.configure(["news", "markets"])
        task = self.generate("public-stale")
        self.assertEqual(
            [(source["status"], source["records"]) for source in task["result"]["sources"]],
            [
                ("unavailable", []),
                ("unavailable", []),
            ],
        )
        self.fixture.drain()
        body = self.fixture.sends[-1]["body"]
        self.assertIn("News: unavailable", body)
        self.assertIn("Markets: unavailable", body)
        self.assertNotIn("5.04", body)

    def test_public_source_removed_during_fetch_is_not_saved(self):
        self.configure(["news", "markets"])
        self.on_get = lambda _: self.configure(["news", "markets"], [])
        task = self.generate("public-removed")
        self.assertEqual(self.calls, [FED])
        self.assertEqual(task["result"]["sources"], [])
        self.fixture.drain()
        self.assertNotIn("Fixture policy announcement", self.fixture.sends[-1]["body"])

    def test_public_briefing_checks_settings_and_age_after_reservation(self):
        for change in ("removed", "too-old"):
            with self.subTest(change=change):
                self.configure(["news"], ["fed_releases"])
                self.responses[FED] = news(self.fixture.now - (48 * 3600 - 2))
                task = self.generate(change)

                def change_after_reservation(_):
                    if change == "removed":
                        self.configure(["news"], [])
                    else:
                        self.fixture.now += 3
                    return self.fixture.adapter

                self.fixture.pilot.sms_adapter = change_after_reservation
                self.fixture.drain()
                self.assertEqual(self.fixture.sends, [])
                with self.fixture.store.read_db() as db:
                    sent = db.execute(
                        "SELECT state,error FROM tasks WHERE parent=?", (task["id"],)
                    ).fetchone()
                self.assertEqual(tuple(sent), ("cancelled", "briefing-no-longer-current"))
        self.assertEqual(self.calls, [FED, FED])

    def test_public_briefing_refuses_redirect_and_unsafe_xml(self):
        for payload in (
            requests.ReadTimeout(),
            Response("", "text/xml", status=302),
            Response("<!DOCTYPE rss><rss/>", "text/xml"),
            Response("x" * (513 * 1024), "text/xml"),
        ):
            self.responses[FED] = payload
            self.configure(["news"], ["fed_releases"])
            task = self.generate(f"refused-{len(self.calls)}")
            self.assertEqual(task["result"]["sources"][0]["status"], "unavailable")
            self.fixture.drain()

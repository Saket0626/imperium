import secrets
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from imperium.pilot import local_review
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.signup_workspace import Workspace
from imperium.pilot.site_phone import Reader
import test_pilot_bandwidth_integration as carrier_fixture
import test_pilot_local_review as google_fixture


def turn(session, text):
    generation, event, token = session.begin(text, browser_request=secrets.token_hex(12))
    return session.generate(text, generation, event, token, site_input=True)


class PhoneProjects(unittest.TestCase):
    def setUp(self):
        self.c = carrier_fixture.BandwidthIntegrationTests()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.c.now = time.time() + 2
        with self.c.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        self.s = LocalVoiceSession(self.c.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        self.s.local_review_enabled = True
        self.addCleanup(self.s.close)
        env = patch.dict("os.environ", {"VANCE_SITE_PREVIEW_ORIGIN": "https://preview.example.test"})
        env.start()
        self.addCleanup(env.stop)

    def sms(self, text, receipt):
        self.c.now += 3
        self.assertTrue(self.c.post([self.c.event(text, receipt)]).startswith("200"))
        while self.c.pilot.run_once():
            self.c.now += 1
        return self.c.payloads[-1]["text"]

    def read(self, url, method="GET", host="preview.example.test"):
        status = []
        content = b"".join(
            Reader(self.c.store)(
                {"PATH_INFO": urlsplit(url).path, "REQUEST_METHOD": method, "HTTP_HOST": host},
                lambda code, headers: status.append(code),
            )
        )
        return status[0], content.decode()

    def test_phone_reads_latest_revision_and_revocation_wins(self):
        pending, cmd = Workspace.request_pairing(self.c.path, "owner")
        self.assertIn("confirmed", self.sms(cmd, "pair"))
        workspace = Workspace.claim_pairing(pending)
        self.assertIsNotNone(workspace)
        self.assertIn(
            "version 1",
            turn(self.s, "Make a page for our car meet. 2027-06-12 at 6 PM at East Hall.")["text"],
        )
        self.assertIn("one hour", turn(self.s, "Share this page with my phone")["text"])
        first = self.sms("Open the car meet page", "lookup")
        url = first.splitlines()[-1]
        self.assertTrue(url.startswith("https://preview.example.test/p/"), first)
        self.assertIn("East Hall", self.read(url)[1])
        self.assertEqual(self.read(url, method="POST")[0], "404 Not Found")
        self.assertEqual(self.read(url, host="other.test")[0], "404 Not Found")
        self.assertIn("version 2", turn(self.s, "Move it to Sunday")["text"])
        self.assertIn("unchanged", turn(self.s, "Move it to Sunday")["text"])
        self.assertIn("page changed", self.sms("For car meet page, move it to Monday", "stale"))
        self.assertEqual(self.sms("Open the car meet page", "fresh").splitlines()[-1], url)
        self.assertIn("version 3", self.sms("For car meet page, move it to Monday", "correct"))
        self.assertIn("Monday, June 14", self.read(url)[1])
        self.c.post([self.c.event("For car meet page, move it to Tuesday", "correct")])
        self.assertIn("Monday, June 14", self.read(url)[1])
        turn(self.s, "Open the car meet page")
        self.c.now += 3
        self.c.post([self.c.event("Open the car meet page", "queued-before-revoke")])
        self.assertTrue(self.c.pilot.run_once())  # Prepare the reply before revoking its grant.
        sent = len(self.c.payloads)
        self.assertIn("access to this page is off", turn(self.s, "Unshare this page")["text"])
        while self.c.pilot.run_once():
            self.c.now += 1
        self.assertEqual(len(self.c.payloads), sent)
        self.assertEqual(self.read(url)[0], "404 Not Found")
        turn(self.s, "Share this page with my phone")
        fresh = self.sms("Open the car meet page", "renew").splitlines()[-1]
        self.assertNotEqual(fresh, url)
        self.c.now += 3601
        self.assertEqual(self.read(fresh)[0], "404 Not Found")

    def test_partial_or_unavailable_creation_keeps_database_empty(self):
        from imperium.pilot.site_chat import CREATE

        self.assertIsNone(CREATE.match("Draft a one page email to my team"))
        self.assertIn("the date", turn(self.s, "Build a site for our car meet")["text"])
        self.assertIn("Dropped", turn(self.s, "Never mind")["text"])
        self.assertIn("unavailable", turn(self.s, "Build a website named Field Notes")["text"])
        with self.c.store.read_db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM chat_site_versions").fetchone()[0], 0)


class EverydayTrial(unittest.TestCase):
    def test_project_inbox_and_calendar_in_one_session(self):
        f = google_fixture.LocalReviewTests()
        f.setUp()
        try:
            s = f.session
            s.local_review_enabled = True
            self.assertIn(
                "version 1",
                turn(s, "Build a page for our car meet. 2027-06-12 at 6 PM at East Hall.")["text"],
            )
            for question, operation in (
                ("Check my unread Gmail", "gmail.search"),
                ("Check when I am free today from 8 AM to 12 PM.", "calendar.availability"),
            ):
                if operation == "calendar.availability":
                    f.model.plan = {
                        "reply": "",
                        "action": {
                            "name": "calendar.plan",
                            "arguments": {
                                "operation": operation,
                                "day": {"kind": "today"},
                                "start_time": "08:00",
                                "end_time": "12:00",
                            },
                        },
                    }
                answer = turn(s, question)
                self.assertIsNotNone(answer["action_id"], answer["text"])
                prepared = local_review.prepare(s, answer["action_id"])
                self.assertEqual(prepared["operation"], operation)
                self.assertEqual(local_review.approve(s, answer["action_id"], prepared["digest"]), "approved")
                self.assertTrue(local_review.run_approved(f.pilot, "owner", answer["action_id"]))
                self.assertEqual(local_review.status(s, answer["action_id"])["state"], "verified")
            self.assertIn("version 1", turn(s, "Open the car meet page")["text"])
            self.assertEqual(f.http.send_count, 0)
        finally:
            f.tearDown()

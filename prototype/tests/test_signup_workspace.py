from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from imperium.pilot.signup_preview import Preview
from imperium.pilot.signup_workspace import Workspace


class SignupTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "signup.sqlite3"
        self.work = Workspace(self.path)
        self.project, _ = self.work.command(None, "Make a signup page for Saturday Car Meet")

    def test_content_capacity_and_restart(self):
        self.work.command(self.project, "Cap it at 2")
        self.work.command(self.project, "Make it darker")
        self.work.command(self.project, "Make it darker")
        self.assertEqual(self.work.get(self.project)["revision"], 3)
        submission = uuid4().hex
        self.assertEqual(self.work.register(self.project, submission, "Pat"), "registered")
        self.assertEqual(self.work.register(self.project, submission, "Pat"), "already")
        self.work.register(self.project, uuid4().hex, "Jo")
        self.work.command(self.project, "Cap it at 1")
        restored = Workspace(self.path)
        row = restored.get(self.project)
        self.assertEqual((row["theme"], row["capacity"], row["filled"]), ("dark", 2, 2))
        self.assertIn("2 people", restored.command(self.project, "How many signed up?")[1])
        other, _ = restored.command(self.project, "Build a registration page for Open House")
        self.assertEqual(restored.get(other)["filled"], 0)
        self.assertEqual(restored.get(self.project)["filled"], 2)

    def test_last_place_is_atomic(self):
        self.work.command(self.project, "Cap it at 1")
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda i: self.work.register(self.project, uuid4().hex, f"Guest {i}"), range(6)))
        self.assertCountEqual(results, ["registered"] + ["full"] * 5)

    def test_real_form_redirect_privacy_and_replay(self):
        self.work.command(self.project, "Cap it at 1")
        preview = Preview(self.work)
        self.addCleanup(preview.close)
        url = preview.url(self.project)
        with urlopen(url) as response:
            html = response.read().decode()
        key = re.search(r'name="submission" value="([a-f0-9]{32})"', html)[1]
        data = urlencode({"submission": key, "name": "Private Guest"}).encode()
        with self.assertRaises(HTTPError) as error:
            urlopen(Request(url, data=data, headers={"Origin": "https://elsewhere.invalid"}))
        self.assertEqual(error.exception.code, 403)
        for phrase in ("Your signup is saved", "already saved"):
            with urlopen(Request(url, data=data, headers={"Origin": preview.origin})) as response:
                body = response.read().decode()
                self.assertIn(phrase, body)
                self.assertIn("Registration is full", body)
                self.assertNotIn("Private Guest", body)
        with self.assertRaises(HTTPError) as error:
            urlopen(url.replace(preview.key, "wrong"))
        self.assertEqual(error.exception.code, 404)


if __name__ == "__main__":
    unittest.main()

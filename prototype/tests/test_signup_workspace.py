from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import re
import sqlite3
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
            results = list(
                pool.map(lambda i: self.work.register(self.project, uuid4().hex, f"Guest {i}"), range(6))
            )
        self.assertCountEqual(results, ["registered"] + ["full"] * 5)

    def test_compound_changes_undo_history_and_stale_edit(self):
        project = self.project
        self.work.command(project, "move it to 2027-04-26, set the venue to East Hall and cap it at 2")
        self.work.command(project, "make it darker and move it to Friday")
        row = self.work.get(project)
        self.assertEqual(
            (row["event_date"], row["capacity"], row["theme"], row["revision"]), ("2027-04-26", 2, "light", 2)
        )
        self.work.command(project, "Make it darker", expected_revision=1)
        self.assertEqual(self.work.get(project)["revision"], 2)
        self.work.command(project, "Make it darker", expected_revision=2)
        self.work.register(project, "c" * 32, "A Guest")
        self.work.command(project, "Undo last edit")
        self.work.command(project, "Undo last edit")
        self.work.command(project, "Undo last edit")
        row = self.work.get(project)
        self.assertEqual(
            (row["revision"], row["event_date"], row["theme"], row["capacity"], row["filled"]),
            (5, "", "light", None, 1),
        )
        self.assertIn("undid revision 2", self.work.history(project)[0])
        self.assertEqual(self.work.guest_list(project), ["A Guest"])

    def test_first_desktop_build_migrates_in_place(self):
        old_path = self.path.with_name("old.sqlite3")
        with closing(sqlite3.connect(old_path)) as db:
            db.executescript("""
                CREATE TABLE project(id TEXT PRIMARY KEY,title TEXT NOT NULL,capacity INTEGER,
                                     theme TEXT NOT NULL DEFAULT 'light',revision INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE registration(project_id TEXT,submission TEXT,name TEXT, PRIMARY KEY(project_id,submission));
                INSERT INTO project VALUES('prior','First event',10,'dark',3);
                INSERT INTO registration VALUES('prior','first','Previous guest');
            """)
        migrated = Workspace(old_path)
        row = migrated.get("prior")
        self.assertEqual(
            (row["title"], row["theme"], row["revision"], row["filled"]), ("First event", "dark", 3, 1)
        )
        migrated.command("prior", "Set the venue to West Hall")
        self.assertEqual(migrated.get("prior")["revision"], 4)
        self.assertEqual(migrated.guest_list("prior"), ["Previous guest"])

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

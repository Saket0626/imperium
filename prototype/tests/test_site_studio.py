import concurrent.futures
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops"))
from imperium.pilot.site_studio_project import Projects, parse_catalog, validate
from imperium.pilot.site_studio_render import ASSETS, render


class SiteProjectsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.db = Projects(self.path / "private.sqlite3")
        self.doc = json.loads((ASSETS / "room-tone-example.json").read_text("utf8"))["doc"]
        self.rows = parse_catalog(ASSETS / "room-tone.csv")
        self.id = self.db.create(self.doc, "sample", self.rows)

    def test_history_restore_and_isolation(self):
        other = self.db.create({**self.doc, "title":"Second"}, "other")
        self.db.change(self.id, 1, "raise budget", {"budget":150})
        self.db.change(self.id, 2, "Restore 1", restore=1)
        reopened = Projects(self.db.path)
        self.assertEqual(reopened.read(self.id), (3, self.doc, self.rows, None))
        self.assertEqual(reopened.read(other)[1]["title"], "Second")
        self.assertEqual(reopened.read(self.id, 2)[1]["budget"], 150)
        with self.assertRaises(ValueError):
            reopened.change(other, 1, "foreign version", restore=2)

    def test_concurrent_changes_do_not_clobber(self):
        def change(amount):
            try:
                return self.db.change(self.id, 1, "edit", {"budget":amount})
            except ValueError:
                return None
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(change, (100, 200)))
        self.assertCountEqual(results, [2, None])
        self.assertEqual(len(self.db.history(self.id)), 2)

    def test_invalid_draft_leaves_site_intact(self):
        for patch in ([], {"budget":True}, {"url":"http://example.com"}, {"theme":"unknown"},
                      {"sections":[]}, {"title":""}, {}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.db.change(self.id, 1, "invalid edit", patch)
        self.assertEqual(self.db.read(self.id)[0], 1)

    def test_catalog_precision_and_rejection(self):
        self.assertEqual(self.rows[0]["cents"], 3250)
        path = self.path/"catalog.csv"
        for cost in ("NaN", "-2", "1.001", "1e2"):
            path.write_text("name,category,cost,description\nWire,Kit,"+cost+",Test",encoding="utf8")
            with self.assertRaises(ValueError):
                parse_catalog(path)

    def test_model_and_csv_are_only_text(self):
        phrase = '</script><img src=x onerror="alert(1)">'
        doc = deepcopy(self.doc)
        doc["sections"][0]["items"][0]["title"] = phrase
        rows = [{**self.rows[0], "name":phrase, "category":phrase}]
        page = render(doc, rows, None)
        self.assertNotIn(phrase, page)
        self.assertIn("&lt;/script&gt;", page)
        self.assertEqual(page.count("<script>"), 1)
        self.assertIn("default-src 'none'", page)

    def test_no_attachment_and_faq_render(self):
        doc = deepcopy(self.doc)
        doc["sections"][0]["kind"] = "faq"
        page = render(validate(doc), [], None)
        self.assertIn("<details>", page)
        self.assertNotIn('id="catalog"', page)
        self.assertNotIn("<img ", page)

    @unittest.skipUnless(sys.platform == "win32", "Windows desktop UI")
    def test_unusable_model_reply_preserves_saved_project_and_recovers(self):
        import tkinter as tk
        from open_site_studio import Studio

        @contextmanager
        def invalid_model(_stop):
            yield lambda brief, current: {"budget": "a lot"}
        root = tk.Tk()
        root.withdraw()
        app = Studio(root, self.path / "desktop", model=invalid_model)
        try:
            app.example()
            original = app.db.read(app.project)
            app.brief.insert("1.0", "Change the budget.")
            app.generate()
            deadline = time.monotonic() + 4
            while app.job and time.monotonic() < deadline:
                root.update()
            self.assertIsNone(app.job)
            self.assertIsNone(app.pending)
            self.assertIn("Draft failed", app.status.get())
            self.assertEqual(app.db.read(app.project), original)
            app.stage_wording(("intro",), "Reviewed introduction.")
            app.discard_draft()
            self.assertEqual(app.db.read(app.project), original)
            app.stage_wording(("intro",), "Reviewed introduction.")
            app.accept()
            self.assertEqual(app.db.read(app.project)[1]["intro"], "Reviewed introduction.")
        finally:
            app.close()


if __name__ == "__main__":
    unittest.main()

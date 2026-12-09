from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops"))
from imperium.pilot.site_studio_design import ROLES, THEMES, Swatches, brief_theme, display_colors, fetch_palette, validate_design
from imperium.pilot.site_studio_project import validate
from imperium.pilot.site_studio_render import ASSETS, render


def palette():
    return {"source": THEMES[0], "mode": "light",
            "colors": {"bg":"#ffffff", "panel":"#ffffff","ink":"#171717","line":"#dedede",
                       "accent":"#bbbbbb","muted":"#cccccc","on":"#ffffff"}}


class SiteDesignTest(unittest.TestCase):
    def test_public_visible_tokens_only(self):
        parser = Swatches()
        parser.feed('<script>--background#aabbcc</script><h3>light</h3><ul>'
                    '<li><span>--<!-- -->background</span><span>#abcdef</span></li>'
                    '<li>--cardurl(file)</li></ul><h3>Other</h3><ul><li>--background#000000</li></ul>'
                    '<h3>dark</h3><ul><li>--backgroundoklch(0.205 0 0)</li></ul>')
        self.assertEqual(parser.colors, {"light":{"background":"#abcdef"}, "dark":{"background":"oklch(0.205 0 0)"}})

    def test_only_exact_public_theme_host(self):
        for url in ("http://21st.dev/@me/themes/test", THEMES[0]+"?q=x",
                    "https://21st.dev.bad/@me/themes/test", THEMES[0]+"/../other"):
            with self.subTest(url=url), patch("imperium.pilot.site_studio_design.HTTPSConnection") as conn:
                with self.assertRaises(ValueError):
                    fetch_palette(url,"light")
                conn.assert_not_called()

    def test_contrast_and_invalid_style_input(self):
        p = palette()
        displayed = display_colors(p)
        self.assertEqual(displayed["muted"], p["colors"]["ink"])
        self.assertNotEqual(displayed["on"], p["colors"]["on"])
        self.assertEqual(p["colors"]["on"], "#ffffff")
        self.assertEqual(set(p["colors"]), set(ROLES))
        doc = json.loads((ASSETS/"room-tone-example.json").read_text("utf8"))["doc"]
        for value in ("red; background:url(https://example.com)", "oklch(5 5 5)", None):
            bad = deepcopy(p)
            bad["colors"]["accent"] = value
            with self.assertRaises(ValueError):
                render({**doc, "design":{"layout":"Index","palette":bad}}, [], None)
        self.assertIs(validate(doc), doc)

    def test_brief_can_request_theme_alone_or_with_content(self):
        self.assertIsNone(brief_theme("Create a dark reference guide"))
        self.assertEqual(brief_theme("Apply "+THEMES[0]+" in dark mode."), (THEMES[0],"dark",True))
        self.assertEqual(brief_theme("Build a guide. Use "+THEMES[0]), (THEMES[0],"light",False))
        with self.assertRaises(ValueError):
            brief_theme("Use "+THEMES[0]+" or "+THEMES[1])
        with self.assertRaises(ValueError):
            brief_theme("Use "+THEMES[0]+" in dark mode and light mode")

    @unittest.skipUnless(sys.platform == "win32", "Windows desktop UI")
    def test_theme_only_edit_skips_model_and_survives_further_edits(self):
        import tkinter as tk
        from open_site_studio import Studio
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk()
            root.withdraw()
            with patch("open_site_studio.session") as model:
                app = Studio(root, directory, model=model)
                try:
                    app.example()
                    old = app.page()
                    app.brief.insert("1.0","Use "+THEMES[0]+" in light mode")
                    with patch("open_site_studio.fetch_palette",return_value=palette()) as fetch:
                        app.generate()
                        deadline = time.monotonic()+5
                        while app.job and time.monotonic()<deadline:
                            root.update()
                            time.sleep(.01)
                        fetch.assert_called_once_with(THEMES[0],"light")
                    model.assert_not_called()
                    self.assertIsNotNone(app.pending)
                    self.assertEqual(app.db.read(app.project)[0],1)
                    app.accept()
                    app.stage_wording(("title",), "Revised")
                    app.accept()
                    self.assertEqual(app.page()[0]["design"]["palette"], palette())
                    app.revs.current(2)
                    app.restore()
                    self.assertEqual(app.page(),old)
                finally:
                    app.close()


if __name__ == "__main__":
    unittest.main()

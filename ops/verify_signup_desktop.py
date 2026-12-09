"""Exercise desktop controls, the browser's actual form POST, and recovery."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest.mock import patch

from open_signup_desktop import Desktop, Preview, Workspace
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until


def run(db, evidence, chrome):
    def start():
        root = tk.Tk()
        root.withdraw()
        workspace = Workspace(db)
        preview = Preview(workspace)
        return root, preview, Desktop(root, workspace, preview)

    root, preview, app = start()
    try:
        for command in ("Make a signup page for Saturday Car Meet", "Cap it at 2", "Make it darker"):
            app.prompt.set(command)
            app.submit()
        with patch("webbrowser.open") as opened:
            app.open_page.invoke()
            url = opened.call_args.args[0]
        with browser(chrome, evidence, profile_prefix="vance-signup-desktop-") as (rpc, js, click, screenshot):
            rpc("Page.navigate", url=url)
            until(lambda: js("!!document.querySelector('#name')"))
            assert js("document.documentElement.className==='dark'")
            js("document.querySelector('#name').value='Demo Guest'")
            click("button")
            until(lambda: js("document.body.innerText.includes('Your signup is saved.')"))
            assert js("document.body.innerText.includes('1 of 2 places filled')")
            rpc("Emulation.setDeviceMetricsOverride", width=360, height=800, deviceScaleFactor=1, mobile=True)
            assert js("document.documentElement.scrollWidth<=innerWidth")
            screenshot("signup-mobile")
        original = app.selected
    finally:
        preview.close()
        root.destroy()
    root, preview, app = start()
    try:
        assert app.selected == original
        app.prompt.set("How many signed up?")
        app.submit()
        assert "1 person has signed up" in app.reply.get()
        print("Desktop creation, edits, Chromium signup, mobile fit and reopening passed.")
    finally:
        preview.close()
        root.destroy()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        run(Path(folder) / "signup.db", args.output.resolve(), args.chrome)

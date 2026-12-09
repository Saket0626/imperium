"""Exercise the owner SMS callback, Windows desktop and browser as one project."""

from argparse import ArgumentParser
import csv
from pathlib import Path
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

from open_signup_desktop import Desktop, Preview, Workspace
from test_pilot_bandwidth_integration import BandwidthIntegrationTests
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(output, chrome):
    carrier = BandwidthIntegrationTests()
    carrier.setUp()
    try:
        carrier.now = time.time() + 2
        with carrier.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")

        def sms(text, event_id):
            carrier.now += 12
            assert carrier.post([carrier.event(text, event_id)]).startswith("200")
            while carrier.pilot.run_once():
                carrier.now += 12
            return carrier.payloads[-1]["text"]

        with tempfile.TemporaryDirectory() as folder:
            home = Workspace(Path(folder) / "home.sqlite3")

            def open_window():
                root = tk.Tk()
                root.withdraw()
                work = home.saved_desktop_choice()
                return root, Desktop(root, work, Preview(work), home=home)

            root, view = open_window()
            try:
                with (
                    patch("open_signup_desktop.filedialog.askopenfilename", return_value=str(carrier.path)),
                    patch("open_signup_desktop.simpledialog.askstring", return_value="owner"),
                ):
                    view.connect_owner()
                assert view.pending and view.workspace.account is None
                assert "confirmed" in sms(view.pair_command, "pair")
                until(lambda: (root.update(), view.workspace.account == "owner")[1], seconds=6)
                assert "Created" in sms("Create a signup page for Night Shift", "create")
                assert "revision 2" in sms(
                    "For Night Shift, move it to 2027-06-12 and cap it at 5", "schedule"
                )
                until(lambda: (root.update(), view.selected is not None)[1], seconds=6)
                project = view.selected
                view.prompt.set("Move it to 2027-06-13, set the venue to Spring Hall and make it darker")
                view.submit()
                assert "revision 3" in view.reply.get()
                with patch("open_signup_desktop.webbrowser.open") as opened:
                    view.open_page.invoke()
                    url = opened.call_args.args[0]
                with browser(chrome, output, profile_prefix="vance-project-handoff-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ):
                    rpc("Page.navigate", url=url)
                    until(lambda: js("!!document.querySelector('#name')"))
                    assert js("document.body.innerText.includes('2027-06-13 · Spring Hall')")
                    assert js("document.documentElement.className==='dark'")
                    js("document.querySelector('#name').value='Fixture Guest'")
                    click("button")
                    until(lambda: js("document.body.innerText.includes('Your signup is saved.')"))
                    screenshot("revised-and-registered")
                assert "page has changed" in sms("For Night Shift, cap it at 6", "stale-edit")
                assert "2027-06-13" in sms("For Night Shift, what changed?", "read-change")
                assert "1 person has signed up" in sms("For Night Shift, how many signed up?", "count")
            finally:
                view.preview.close()
                root.destroy()
            root, view = open_window()
            try:
                assert view.selected == project and view.workspace.account == "owner"
                export = Path(folder) / "guests.csv"
                with patch("open_signup_desktop.filedialog.asksaveasfilename", return_value=str(export)):
                    view.export_guests()
                with export.open(encoding="utf-8-sig", newline="") as stream:
                    assert list(csv.reader(stream)) == [["Name"], ["Fixture Guest"]]
                assert "revision 4" in sms("For Night Shift, undo last edit", "undo")
                row = view.workspace.get(project)
                assert (row["event_date"], row["theme"], row["filled"]) == ("2027-06-12", "light", 1)
                view.disconnect_owner()
                assert "paused" in sms("For Night Shift, show details", "disconnected")
                assert home.saved_desktop_choice() is home
            finally:
                view.preview.close()
                root.destroy()
    finally:
        carrier.doCleanups()
    print(
        "Paired SMS fixture, desktop revision, browser registration, SMS readback, restart, CSV, undo and disconnect passed."
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(args.output.resolve(), args.chrome)

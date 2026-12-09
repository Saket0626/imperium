"""Exercise actual local inference, desktop review, exports, history and Chromium."""
import argparse
import csv
import json
from pathlib import Path
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

from open_site_studio import ASSETS, COVER, Studio
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def draft(app, brief):
    app.brief.delete("1.0", "end")
    app.brief.insert("1.0", brief)
    started = time.monotonic()
    app.generate()
    while app.job:
        if time.monotonic() - started > 370:
            raise TimeoutError("Desktop generation timed out")
        app.root.update()
        time.sleep(.04)
    assert app.pending, app.status.get()
    return round(time.monotonic() - started, 2)


def desktop(directory, output):
    def start():
        root = tk.Tk()
        root.withdraw()
        return Studio(root, directory)

    app = start()
    times = []
    try:
        with patch("open_site_studio.filedialog.askopenfilename", side_effect=[
                str(ASSETS/"room-tone.csv"), str(COVER)]):
            app.attach.invoke()
            app.art.invoke()
        times.append(draft(app, "Design a forest-themed field guide called Tape Library. "
                           "The equipment budget is 120 dollars. Give the recording club a short "
                           "checklist for labeling its takes and a FAQ about organizing its recordings."))
        assert not app.db.list()
        assert app.pending[3]["title"] == "Tape Library" and app.pending[3]["budget"] == 120
        app.apply.invoke()
        project = app.project
        original = app.db.read(project)[1:]
        assert len(original[1]) == 8 and original[2] == COVER.read_bytes()
        times.append(draft(app, "Change only the equipment budget to 95 dollars. Keep everything else."))
        assert app.db.read(project)[0] == 1
        with patch("open_site_studio.webbrowser.open") as opened:
            app.preview()
            assert opened.called
        app.apply.invoke()
        _, changed, rows, cover = app.db.read(project)
        assert changed == {**original[0], "budget":95} and (rows, cover) == original[1:]
        app.stage_wording(("sections",0,"items",0,"body"), "Label each take before the next song.")
        app.apply.invoke()
        with patch("open_site_studio.filedialog.asksaveasfilename", return_value=str(output/"Tape Library.html")):
            app.save_html()
        app.revs.current(2)
        app.restore()
        assert app.db.read(project)[0] == 4 and app.db.read(project)[1:] == original
    finally:
        app.close()
    app = start()
    try:
        assert app.project == project and app.version() == 4
        app.example()
        page = output / "Room Tone After Hours.html"
        with patch("open_site_studio.filedialog.asksaveasfilename", return_value=str(page)):
            app.save_html()
    finally:
        app.close()
    return times, page


def browser_proof(chrome, output, page):
    with browser(chrome, output, profile_prefix="vance-site-studio-") as (rpc, js, click, screenshot):
        rpc("Network.enable")
        rpc("Network.emulateNetworkConditions", offline=True, latency=0, downloadThroughput=0, uploadThroughput=0)
        rpc("Page.navigate", url=(output/"Tape Library.html").resolve().as_uri())
        until(lambda: js("document.querySelector('h1')?.textContent==='Tape Library'"))
        assert js("document.body.textContent.includes('Label each take before the next song.')")
        assert js("document.documentElement.dataset.theme==='forest'")
        assert js("document.querySelector('output').textContent.includes('$95.00 remaining')")
        rpc("Page.navigate", url=page.resolve().as_uri())
        until(lambda: js("document.querySelector('h1')?.textContent==='Room Tone After Hours'"))
        assert js("document.querySelector('.hero img').naturalWidth>0")
        assert js("document.querySelector('output').textContent.includes('$95.00 remaining')")
        screenshot("site-desktop")
        click(".gear:nth-child(1) input")
        click(".gear:nth-child(2) input")
        assert js("document.querySelector('output').textContent==='2 selected · $47.25 · $47.75 remaining'")
        js("const s=document.querySelector('select'); s.value='Recording'; s.dispatchEvent(new Event('change',{bubbles:true}))")
        assert js("document.querySelectorAll('.gear:not([hidden])').length===2")
        js("const q=document.querySelector('[type=search]');q.value='recorder';q.dispatchEvent(new Event('input',{bubbles:true}))")
        assert js("document.querySelectorAll('.gear:not([hidden])').length===1")
        js("q.value='no matches';q.dispatchEvent(new Event('input',{bubbles:true}))")
        assert js("!document.querySelector('#empty').hidden")
        rpc("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(output.resolve()))
        click("#download")
        csvpath = until(lambda: next(output.glob("selection*.csv"), None))
        with csvpath.open(encoding="utf8", newline="") as handle:
            assert list(csv.reader(handle)) == [["Name","Category","USD"],
                ["Field recorder","Recording","32.50"],["Dynamic microphone","Microphones","14.75"]]
        click(".check input")
        assert js("document.querySelector('.check input').checked")
        rpc("Emulation.setDeviceMetricsOverride", width=360, height=780, deviceScaleFactor=1, mobile=True)
        assert js("document.documentElement.scrollWidth<=innerWidth")
        screenshot("site-mobile")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--chrome", default=r"C:\Program Files\Google\Chrome\Application\chrome.exe", type=Path)
    args = cli.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as directory:
        times, page = desktop(directory, args.output)
        browser_proof(args.chrome, args.output, page)
    print(json.dumps({"desktop_model_job_seconds": times, "export": str(page), "browser": "offline pass"}))

"""Read real 21st public palettes, stage via desktop, then verify each offline export."""
import argparse
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

from open_site_studio import ROOT, Studio
from verify_site_studio import draft
from imperium.pilot.site_studio_design import THEMES
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


CASES = (("Editorial", THEMES[0], "light"), ("Sleeve", THEMES[0], "dark"), ("Index", THEMES[2], "light"))


def generate(output):
    with tempfile.TemporaryDirectory() as state:
        root = tk.Tk()
        root.withdraw()
        app = Studio(root, state)
        try:
            app.example()
            original = app.page()
            for index, (layout, source, mode) in enumerate(CASES, 1):
                app.choose_design()
                dialog = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
                controls = dialog.winfo_children()[0].winfo_children()
                pickers = [w for w in controls if isinstance(w, ttk.Combobox)]
                for widget, value in zip(pickers, (layout, source, mode)):
                    widget.set(value)
                next(w for w in controls if isinstance(w, ttk.Button) and w["text"]=="Use this design").invoke()
                deadline = time.monotonic()+20
                while not app.pending and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.02)
                assert app.pending and not dialog.winfo_exists()
                assert app.version() == index
                app.apply.invoke()
                doc, rows, cover = app.page()
                assert {k:v for k,v in doc.items() if k!="design"} == original[0]
                assert rows == original[1] and cover == original[2]
                assert doc["design"]["palette"]["source"] == source
                with patch("open_site_studio.filedialog.asksaveasfilename", return_value=str(output/(layout+".html"))):
                    app.save_html()
            app.revs.current(3)
            app.restore()
            assert app.page()==original
        finally:
            app.close()


def verify(output, chrome):
    with browser(chrome, output, profile_prefix="vance-design-preview-") as (rpc, js, click, screenshot):
        rpc("Network.enable")
        rpc("Network.emulateNetworkConditions", offline=True,latency=0,downloadThroughput=0,uploadThroughput=0)
        for layout, source, mode in CASES:
            rpc("Page.navigate",url=(output/(layout+".html")).resolve().as_uri())
            until(lambda:js("document.documentElement.dataset.layout")==layout.lower())
            assert js("document.querySelector('footer a').href")==source
            assert js("getComputedStyle(document.documentElement).colorScheme")==mode
            assert js("document.querySelector('.hero img').naturalWidth>0")
            click(".gear input")
            until(lambda:js("!!document.querySelector('number-flow')?.shadowRoot"))
            assert js("document.querySelector('number-flow').value") == 32.5
            assert js("document.querySelector('output').textContent")=="1 selected · $32.50 · $62.50 remaining"
            if layout=="Index":
                click(".contents a:last-child")
                assert js("location.hash")=="#s1"
                js("window.scrollTo({top:0,behavior:'instant'})")
            screenshot(layout+"-desktop")
            rpc("Emulation.setDeviceMetricsOverride",width=360,height=800,deviceScaleFactor=1,mobile=True)
            assert js("document.documentElement.scrollWidth<=innerWidth")
            screenshot(layout+"-mobile")
            rpc("Emulation.setDeviceMetricsOverride",width=1440,height=1100,deviceScaleFactor=1,mobile=False)


def model_example(output, chrome):
    with tempfile.TemporaryDirectory() as state:
        root = tk.Tk()
        root.withdraw()
        app = Studio(root,state)
        try:
            cover = ROOT / "prototype/imperium/pilot/voice_lab/assets/rhythm-study.jpg"
            with patch("open_site_studio.filedialog.askopenfilename", return_value=str(cover)):
                app.art.invoke()
            brief = ("Build a one-page practice companion for drummers named Offbeat. Use the Sleeve layout. "
                     "Intro: A ten-minute practice for the space between clicks. Give exactly two sections: "
                     "a three-part routine (two minutes counting aloud, four minutes playing alternate eighth "
                     "notes, four minutes leaving the last beat silent) and a brief end-of-session checklist. "
                     "Keep each item to a single sentence. Use "+THEMES[0]+" in light mode.")
            creation = draft(app, brief)
            app.accept()
            before = app.page()[0]
            assert before["title"]=="Offbeat" and before["design"]["layout"]=="Sleeve"
            assert before["design"]["palette"]["mode"] == "light"
            with patch("open_site_studio.filedialog.asksaveasfilename", return_value=str(output/"Offbeat.html")):
                app.save_html()
            revision = draft(app, "Use "+THEMES[0]+" in dark mode.")
            app.accept()
            after = app.page()[0]
            assert after["design"]["palette"]["mode"] == "dark"
            assert all(before[k]==after[k] for k in before if k!="design")
            print(f"Offbeat from brief: {creation:.2f}s. Theme-only revision: {revision:.2f}s.")
        finally:
            app.close()
    with browser(chrome, output, profile_prefix="vance-offbeat-") as (rpc, js, click, screenshot):
        rpc("Network.enable")
        rpc("Network.emulateNetworkConditions", offline=True, latency=0, downloadThroughput=0, uploadThroughput=0)
        rpc("Page.navigate",url=(output/"Offbeat.html").resolve().as_uri())
        until(lambda:js("document.querySelector('h1')?.textContent==='Offbeat'"))
        assert js("document.querySelector('.hero img').naturalWidth>0")
        assert js("document.querySelectorAll('.section-body').length===2")
        click(".check input")
        assert js("document.querySelector('.check input').checked")
        screenshot("Offbeat")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", action="store_true")
    parser.add_argument("--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    generate(args.output)
    verify(args.output, args.chrome)
    if args.model:
        model_example(args.output, args.chrome)
    print("Three live 21st palette imports, desktop revisions and offline desktop/mobile browser exports passed.")

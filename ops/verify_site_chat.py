"""Exercise ordinary Studio chat, private browser preview, edits, undo, and restart."""

import argparse
import json
from pathlib import Path
import threading
import time
from urllib.error import HTTPError
from urllib.request import urlopen
from urllib.parse import urlsplit
from contextlib import nullcontext

from test_voice_studio_workflow import browser, BrowserVoiceLab, review_fixture, serve, until


def run(output, chrome, live_model=None):
    output.mkdir(parents=True, exist_ok=False)
    f = review_fixture.LocalReviewTests()
    f.setUp()
    f.now = time.time()
    if live_model:
        from imperium.pilot.reasoning import ChatReasoner

        port, key = live_model.args
        f.pilot.reasoner = ChatReasoner(
            f"http://127.0.0.1:{port}/v1/chat/completions", "vance-local", api_key=key
        )
    try:
        for visit in range(2):
            lab = BrowserVoiceLab(f.pilot, "owner", port=0, lifetime=600, local_reviews=True)
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with browser(chrome, output, profile_prefix="vance-site-chat-") as (
                        rpc,
                        js,
                        click,
                        screenshot,
                    ):
                        rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            )
                        )
                        click("#setup-skip")
                        js(
                            "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
                        )

                        def say(text, expected, seconds=20):
                            until(lambda: js("!document.querySelector('#send').disabled"))
                            js("document.querySelector('#text').value=" + json.dumps(text))
                            click("#send")
                            until(
                                lambda: js(
                                    "document.querySelector('#thread').innerText.includes("
                                    + json.dumps(expected)
                                    + ")"
                                ),
                                seconds=seconds,
                            )

                        def link():
                            return js(
                                "document.querySelector('#thread a[href^=\"/site-preview/\"]:last-of-type')?.href"
                            )

                        if not visit:
                            say("Make a page for our Saturday car meet", "the local start time")
                            say("2027-06-12 at 6 PM at East Hall. Parking: North lot.", "version 1")
                            url = until(link)

                            def read():
                                with urlopen(url, timeout=3) as page:
                                    return page.read().decode()

                            initial = read()
                            assert (
                                "Saturday, June 12, 2027" in initial
                                and "East Hall" in initial
                                and "North lot" in initial
                            )
                            say(
                                "Move it to Sunday and put parking directions above the schedule", "version 2"
                            )
                            revised = read()
                            assert "Sunday, June 13, 2027" in revised and revised.index(
                                "<h2>Parking directions"
                            ) < revised.index("<h2>Schedule")
                            (output / "Car Meet.html").write_text(revised, encoding="utf-8")
                            screenshot("chat-project")
                            say("Undo that last change", "version 3")
                            assert read() == initial
                            assert link() == url
                            if live_model:
                                say(
                                    "Build a website named Signal Garden, a two-section guide for keeping a field notebook. Use the Index layout.",
                                    "Saved Signal Garden",
                                    220,
                                )
                                saved = js(
                                    "[...document.querySelectorAll('#thread a[href^=\"/site-preview/\"]')].at(-1).href"
                                )
                                say(
                                    "Rename the page to Signal Atlas. Change only the title.",
                                    "Preview them",
                                    160,
                                )
                                draft = js(
                                    "[...document.querySelectorAll('#thread a[href^=\"/site-preview/\"]')].at(-1).href"
                                )
                                with urlopen(draft) as page:
                                    assert "<h1>Signal Atlas</h1>" in page.read().decode()
                                with urlopen(saved) as page:
                                    assert "<h1>Signal Garden</h1>" in page.read().decode()
                                say("Save site edit", "Saved Signal Atlas")
                                with urlopen(saved) as page:
                                    assert "<h1>Signal Atlas</h1>" in page.read().decode()
                        else:
                            say("Open the car meet page", "version 3")
                            assert until(link) != url
                            rpc("Page.navigate", url=link())
                            until(
                                lambda: js("document.querySelector('h1')?.textContent.includes('car meet')")
                            )
                            assert js("document.body.innerText.includes('North lot')")
                            assert (
                                js("document.getElementById('save-event')?.textContent") == "Download details"
                            )
                            screenshot("reopened-site")
                            rpc(
                                "Browser.setDownloadBehavior",
                                behavior="allow",
                                downloadPath=str(output.resolve()),
                            )
                            click("#save-event")
                            details = output / "event-details.txt"
                            until(lambda: details.is_file())
                            assert all(
                                value in details.read_text("utf-8")
                                for value in ("East Hall", "North lot", "6:00 PM")
                            )
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=360,
                                height=800,
                                deviceScaleFactor=1,
                                mobile=True,
                            )
                            assert js("document.documentElement.scrollWidth<=innerWidth")
                            screenshot("reopened-site-mobile")
                            try:
                                urlopen(lab.origin + urlsplit(url).path, timeout=3)
                            except HTTPError as exc:
                                assert exc.code == 404
                            else:
                                raise AssertionError("Retired session preview remained active")
                finally:
                    server.shutdown()
                    thread.join(3)
    finally:
        f.tearDown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", action="store_true")
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    from site_studio_model import session

    with session() if args.model else nullcontext(None) as live_model:
        run(args.output, args.chrome, live_model)
    print(
        "Two real Studio browser sessions passed private site creation, correction, stable preview, undo, and reopen."
    )

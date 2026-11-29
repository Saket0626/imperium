"""Actual authenticated Chrome Calendar form and reviewed disposable Google effect."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
from threading import Thread
import time
from unittest.mock import patch

from websockets.sync.server import serve
from imperium.pilot.local_voice import BrowserVoiceLab
from test_pilot_local_review import LocalReviewTests
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until


@contextmanager
def room(pilot):
    lab = BrowserVoiceLab(pilot, "owner", port=0, lifetime=180, local_reviews=True)
    with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield lab
        finally:
            lab.idle.wait(5)
            if lab.local_review_worker:
                lab.local_review_worker.join(5)
            server.shutdown()
            thread.join(3)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual Chrome/host and disposable Google HTTP fixture",
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = LocalReviewTests()
    f.setUp()
    f.session.close()
    token = f.tokens.load("owner")
    f.now = time.time()
    f.tokens.save("owner", {**token, "expires_at": f.now + 3600})
    panel = "#studio-calendar-entry-panel"
    title = "Prototype review — Mia"

    def count():
        with f.store.read_db() as db:
            return {
                kind: db.execute("SELECT count(*) FROM tasks WHERE kind=?", (kind,)).fetchone()[0]
                for kind in ("action", "sms")
            }

    try:
        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
            ) as outbound,
            patch.object(f.model, "respond", side_effect=AssertionError("exact form invoked model")) as model,
            room(f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-calendar-entry-chrome-") as (rpc, js, click, shot),
        ):
            rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!document.getElementById('studio-onboarding').hidden"):
                click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
            )
            until(
                lambda: js("document.body.dataset.stage==='room'&&!document.getElementById('send').disabled")
            )
            js(
                """window.wire=[];window.reviews=[];window.replies=[];const oldSend=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{wire.push(JSON.parse(data))}catch{}return oldSend.call(this,data)};ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review')reviews.push(v);if(v.type==='reply')replies.push(v)}catch{}});"""
            )
            click('[data-workspace-destination="activity"]')

            def open_panel():
                until(
                    lambda: js(
                        "!document.getElementById('studio-calendar-entry-control').hidden&&!document.getElementById('studio-calendar-entry-open').disabled"
                    ),
                    seconds=15,
                )
                click("#studio-calendar-entry-open")
                until(lambda: js(f"!!document.querySelector('{panel} textarea')"))

            def fill(start_date, start_clock, end_date, end_clock):
                fields = [title, start_date, start_clock, end_date, end_clock]
                js(
                    f"Array.from(document.querySelectorAll('{panel} textarea,{panel} input')).forEach((e,i)=>{{e.value={json.dumps(fields)}[i];e.dispatchEvent(new Event('input',{{bubbles:true}}))}})"
                )

            def button(text, starts=False):
                match = (
                    f"b.textContent.startsWith({json.dumps(text)})"
                    if starts
                    else f"b.textContent==={json.dumps(text)}"
                )
                expr = f"Array.from(document.querySelectorAll('{panel} button')).find(b=>{match})"
                until(lambda: js(f"!!({expr})&&!({expr}).disabled"))
                js(f"({expr}).click()")

            open_panel()
            shot("01-exact-calendar-form")
            fill("2027-03-14", "02:30", "2027-03-14", "04:00")
            button("Check times")
            until(lambda: js(f"document.querySelector('{panel}').innerText.includes('does not exist')"))
            assert count() == {"action": 0, "sms": 0} and not f.http.calls
            shot("02-dst-gap-rejected")
            mark("actual-host-dst-gap-refused-no-effect")
            fill("2027-11-07", "01:30", "2027-11-07", "02:15")
            button("Check times")
            until(lambda: js(f"document.querySelector('{panel}').innerText.includes('Start occurs twice')"))
            shot("03-explicit-dst-choice")
            button("Second start", starts=True)
            until(
                lambda: js(f"document.querySelector('{panel}').innerText.includes('Exact event for review')")
            )
            assert js(f"document.querySelector('{panel}').innerText.includes('UTC-06:00')")
            assert js(
                "wire.filter(w=>w.type==='studio-calendar-entry-check').every(w=>!Object.hasOwn(w,'summary')&&!Object.hasOwn(w,'timezone'))"
            )
            assert count() == {"action": 0, "sms": 0} and not f.http.calls
            shot("04-literal-preview-exact-offset")
            mark("actual-dst-fold-selection-inert-preview")
            js(
                "document.getElementById('text').value='Unsent draft';document.getElementById('text').dispatchEvent(new Event('input'))"
            )
            button("Request exact review")
            until(lambda: js(f"document.querySelector('{panel}').innerText.includes('unsent chat draft')"))
            assert js("document.getElementById('text').value==='Unsent draft'")
            assert count() == {"action": 0, "sms": 0}
            js(
                "document.getElementById('text').value='';document.getElementById('text').dispatchEvent(new Event('input'))"
            )
            button("Request exact review")
            until(
                lambda: js(
                    "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                ),
                seconds=15,
            )
            review = js("reviews.at(-1).review")
            action = review["action_id"]
            expected = {
                "summary": title,
                "start": "2027-11-07T01:30:00-06:00",
                "end": "2027-11-07T02:15:00-06:00",
                "timezone": "America/Chicago",
                "calendar_id": "primary",
                "attendees": [],
                "send_updates": "none",
            }
            assert review["operation"] == "calendar.create" and review["arguments"] == expected
            assert f.store.task(action)["state"] == "proposed" and not f.http.calls
            assert js(
                "replies.at(-1).timing.model_ms===0&&replies.at(-1).timing.planning_path==='exact-owner-calendar-event-form'"
            )
            shot("05-exact-separate-owner-review")
            mark("genuine-owner-review-preserves-composer-and-exact-event")
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"] == "verified", seconds=20)
            until(
                lambda: js(
                    "document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"
                ),
                seconds=20,
            )
            assert f.http.create_count == 1 and len(f.http.events) == 1
            [(calendar, event_id)] = f.http.events
            remote = f.http.events[(calendar, event_id)]
            assert calendar == "primary" and remote["summary"] == title and remote["attendees"] == []
            assert remote["start"] == {"dateTime": expected["start"], "timeZone": expected["timezone"]}
            assert remote["end"] == {"dateTime": expected["end"], "timeZone": expected["timezone"]}
            creates = [call for call in f.http.calls if call[0] == "POST"]
            assert len(creates) == 1 and creates[0][2]["params"] == {"sendUpdates": "none"}
            assert any(call[0] == "GET" and call[1].endswith("/" + event_id) for call in f.http.calls)
            assert count() == {"action": 1, "sms": 0}
            assert not model.called and not outbound.called
            shot("06-verified-calendar-receipt")
            mark(
                "one-exact-provider-fixture-event-readback",
                methods=[call[0] for call in f.http.calls],
                model_calls=0,
                event_count=1,
            )
            click('[data-workspace-destination="activity"]')
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, mobile=False, deviceScaleFactor=1
            )
            open_panel()
            fill("2027-02-03", "12:30", "2027-02-03", "13:15")
            button("Check times")
            until(
                lambda: js(f"document.querySelector('{panel}').innerText.includes('Exact event for review')")
            )
            js(f"document.querySelector('{panel}').scrollIntoView({{block:'center'}})")
            assert js("document.documentElement.scrollWidth<=innerWidth")
            shot("07-mobile-calendar-preview")
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Session ended'"))
            assert f.http.create_count == 1 and count() == {"action": 1, "sms": 0}
            mark("mobile-preview-no-second-effect-session-ended")
        mark("closed", complete=True)
    finally:
        f.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)

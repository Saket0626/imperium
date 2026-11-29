"""Real local Studio: one verified Calendar read -> selected availability -> exact Gmail review."""

import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from imperium.pilot.google import CALENDAR_URL, GoogleConnector
from test_pilot_google import Response
from test_pilot_local_review import LocalReviewTests
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    root = Path(__file__).resolve().parents[1]
    paths = [
        "ops/test_voice_studio_calendar_offer.py",
        *[
            "prototype/imperium/pilot/" + x
            for x in [
                "studio_calendar_offer.py",
                "calendar_open_times.py",
                "engine.py",
                "store.py",
                "local_voice.py",
                "local_review.py",
                "voice_conversation.py",
            "revisions.py",
            "profiles.py",
            "voice_lab/speech-boundary-refinements.js",
                "voice_lab/calendar-offer-panel.js",
                "voice_lab/index.html",
                "voice_lab/studio.js",
                "voice_lab/voice.js",
                "voice_lab/studio.css",
            ]
        ],
    ]

    def hashes():
        return {path: sha256((root / path).read_bytes()).hexdigest() for path in paths}

    frozen = hashes()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "evidence": "Actual authenticated Chrome Studio; disposable GoogleHTTP fixture, no live provider or physical hearing",
        "source_sha256": frozen,
        "stages": [],
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = LocalReviewTests()
    f.setUp()
    f.session.close()
    try:
        f.now = time.time()
        f.store.clock = time.time
        f.tokens.save("owner", f.tokens.load("owner") | {"expires_at": f.now + 3600})
        f.pilot.connector = lambda account: GoogleConnector(
            account, f.tokens, session=f.http, clock=time.time
        )
        zone = ZoneInfo("America/Chicago")
        day = (datetime.now(zone) + timedelta(days=2)).date()
        start = datetime.fromisoformat(f"{day}T12:00:00").replace(tzinfo=zone)
        busy_start = (start + timedelta(hours=1)).astimezone(timezone.utc).isoformat()
        busy_end = (start + timedelta(hours=2, minutes=30)).astimezone(timezone.utc).isoformat()

        def freebusy(method, url, kwargs):
            assert method == "POST" and url == CALENDAR_URL + "/freeBusy"
            return Response(
                {
                    "timeMin": kwargs["json"]["timeMin"],
                    "timeMax": kwargs["json"]["timeMax"],
                    "calendars": {"primary": {"busy": [{"start": busy_start, "end": busy_end}]}},
                }
            )

        f.http.override = freebusy
        f.model.plan = {
            "reply": "",
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.availability",
                    "day": {"kind": "date", "value": day.isoformat()},
                    "start_time": "12:00",
                    "end_time": "16:00",
                    "timezone": "America/Chicago",
                },
            },
        }
        first = f"Check my Calendar availability on {day.strftime('%B')} {day.day}, {day.year} between noon and 4 PM."
        panel = "#studio-calendar-offer"
        with (
            patch("requests.Session.send", side_effect=AssertionError("real network request")) as network,
            room(f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-calendar-offer-chrome-") as (rpc, js, click, shot),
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
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.offerReviews=[];window.offerReplies=[];window.offerDetails=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)offerReviews.push(v.review);if(v.type==='reply')offerReplies.push(v);if(v.type==='studio-action-detail')offerDetails.push(v)}catch{}})"
            )

            def turn(text):
                js(
                    f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input'))"
                )
                click("#send")

            def review(operation, minimum=1):
                until(
                    lambda: js(
                        f"offerReviews.filter(r=>r.operation==={json.dumps(operation)}).length>={minimum}&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                    ),
                    seconds=25,
                )
                return js(f"offerReviews.filter(r=>r.operation==={json.dumps(operation)}).at(-1)")

            turn(first)
            original = review("calendar.availability")
            a = original["action_id"]
            assert f.store.task(a)["state"] == "proposed" and not f.http.calls
            click(".action-controls button.primary")
            until(lambda: f.store.task(a)["state"] == "verified", seconds=25)
            until(
                lambda: js(
                    "document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"
                ),
                seconds=20,
            )
            before = deepcopy(f.http.calls)
            model_count = len(f.model.contexts)
            assert len(before) == 1 and f.http.send_count == 0

            def open_panel():
                click('[data-workspace-destination="activity"]')
                until(
                    lambda: js(
                        f"[...document.querySelectorAll('#studio-tasks li')].some(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(a)}))"
                    ),
                    seconds=25,
                )
                js(
                    f"(()=>{{const r=[...document.querySelectorAll('#studio-tasks li')].find(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(a)}));const b=r.querySelector('.task-detail-toggle');if(b.getAttribute('aria-expanded')==='true')b.click();}})()"
                )
                js(
                    f"(()=>{{const r=[...document.querySelectorAll('#studio-tasks li')].find(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(a)}));r.querySelector('.task-detail-toggle').click();}})()"
                )
                expr = "[...document.querySelectorAll('#studio-tasks button')].find(b=>b.textContent==='Offer these times by email')"
                until(lambda: js("!!(" + expr + ")"), seconds=15)
                js("(" + expr + ").click()")
                until(
                    lambda: js(
                        f"!document.querySelector('{panel}').hidden&&document.querySelectorAll('{panel} input[type=checkbox]').length===2"
                    )
                )

            open_panel()
            shot("01-saved-availability-offer")
            assert js("offerDetails.at(-1).detail.calendar_offer.windows.length===2")
            assert before == f.http.calls

            def fill():
                js(
                    f"(()=>{{const p=document.querySelector('{panel}'),e=p.querySelector('input[type=email]');e.value='joe@example.test';e.dispatchEvent(new Event('input',{{bubbles:true}}));[...p.querySelectorAll('input[type=checkbox]')].forEach(c=>c.click());const t=p.querySelectorAll('input[type=time]');t[3].value='15:00';t[3].dispatchEvent(new Event('input',{{bubbles:true}}));}})()"
                )

            def prepare():
                expr = f"[...document.querySelectorAll('{panel} button')].find(b=>b.textContent==='Prepare email for review')"
                until(lambda: js("!!(" + expr + ")&&!(" + expr + ").disabled"))
                js("(" + expr + ").click()")

            fill()
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js(f"document.querySelector('{panel}').scrollIntoView({{block:'center'}})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("02-mobile-window-selection")
            rpc("Emulation.clearDeviceMetricsOverride")
            js(
                "document.getElementById('text').value='Unsent draft';document.getElementById('text').dispatchEvent(new Event('input'))"
            )
            prepare()
            assert js("document.getElementById('text').value==='Unsent draft'") and before == f.http.calls
            js(
                "document.getElementById('text').value='';document.getElementById('text').dispatchEvent(new Event('input'))"
            )
            prepare()
            try:
                mail = review("gmail.send")
            except TimeoutError:
                shot("diagnostic-review-timeout")
                print(
                    json.dumps(
                        js(
                            "({replies:offerReplies,reviews:offerReviews,visible:document.querySelector('#studio-calendar-offer').innerText,thread:document.getElementById('thread').innerText,composer:document.getElementById('text').value})"
                        ),
                        indent=2,
                    )
                )
                raise
            action = mail["action_id"]
            payload = mail["arguments"]
            assert payload["to"] == "joe@example.test" and payload["subject"] == "Meeting time options"
            assert (
                "12:00 PM" in payload["body"]
                and "2:30 PM" in payload["body"]
                and "3:00 PM" in payload["body"]
                and "4:00 PM" not in payload["body"]
            )
            assert "Availability may have changed" in payload["body"] and day.isoformat() in payload["body"]
            assert (
                f.store.task(action)["state"] == "proposed"
                and before == f.http.calls
                and model_count == len(f.model.contexts)
            )
            assert js("offerReplies.at(-1).timing.model_ms===0")
            assert js(
                "document.getElementById('thread').textContent.includes('Prepare an email to joe@example.test offering 2 meeting windows')&&!document.getElementById('thread').textContent.includes('source_digest')"
            )
            assert js("document.querySelector('.action-payload dt')?.textContent==='Recipient'")
            assert mail["expires_at"] == f.store.task(action)["args"]["calendar_offer"]["expires_at"]
            shot("03-exact-email-review")
            mark(
                "actual-selected-two-open-windows-inert-proposal-preserved-composer",
                calendar_reads=1,
                model_calls_after_check=0,
                mail_writes_before_approval=0,
            )
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"] == "verified", seconds=25)
            until(
                lambda: js(
                    "document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"
                ),
                seconds=20,
            )
            assert f.http.send_count == 1
            message = f.http.parsed("sent1")
            assert (
                str(message["To"]) == payload["to"]
                and str(message["Subject"]) == payload["subject"]
                and message.get_body().get_content().replace("\r\n", "\n").strip() == payload["body"]
            )
            assert not f.pilot.run_once() and not network.called
            shot("04-verified-email-receipt")
            mark("one-approved-exact-send-and-provider-readback", mail_writes=1, normalized_mime_exact=True)
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
            assert js(f"document.querySelector('{panel}').hidden")
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
        assert frozen == hashes()
        mark("closed", complete=True, owned_browser_closed=True, source_unchanged=True)
    finally:
        f.doCleanups()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

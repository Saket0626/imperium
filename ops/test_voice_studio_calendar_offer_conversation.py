"""Actual Studio natural reference -> positive display -> exact address question -> reviewed mail."""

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
        "ops/test_voice_studio_calendar_offer_conversation.py",
        *[
            "prototype/imperium/pilot/" + x
            for x in (
                "calendar_offer_conversation.py",
                "studio_calendar_offer.py",
                "calendar_open_times.py",
                "work_status.py",
                "engine.py",
                "store.py",
                "local_voice.py",
                "local_review.py",
                "voice_conversation.py",
                "privacy.py",
                "revisions.py",
                "profiles.py",
                "voice_lab/index.html",
                "voice_lab/studio.js",
                "voice_lab/voice.js",
                "voice_lab/speech-tail-grouping.js",
            )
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
        "evidence": "actual authenticated Chrome Studio text display + disposable GoogleHTTP, no live carrier/provider or physical hearing",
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

        def rows():
            with f.store.read_db() as db:
                return [
                    dict(row)
                    for row in db.execute(
                        "SELECT event_id,epoch,proof,acknowledged FROM calendar_offer_conversation_receipts WHERE account_id=? ORDER BY acknowledged",
                        ("owner",),
                    )
                ]

        with (
            patch("requests.Session.send", side_effect=AssertionError("real network request")) as network,
            room(f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-calendar-natural-offer-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ),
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
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.offerReviews=[];window.offerReplies=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)offerReviews.push(v.review);if(v.type==='reply')offerReplies.push(v)}catch{}})"
            )
            assert js(
                "typeof VanceSpeechTailGrouping==='object'&&typeof VanceSpeechTailGrouping.group==='function'"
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
            read = review("calendar.availability")
            a = read["action_id"]
            assert not f.http.calls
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
            turn("What open times did my last Calendar check show?")
            until(lambda: len(rows()) == 1, seconds=20)
            display = rows()[0]
            assert json.loads(display["proof"])["kind"] == "display"
            assert js(
                "offerReplies.at(-1).timing.work_status.resolution==='saved-open-times'&&offerReplies.at(-1).timing.model_ms===0"
            )
            assert before == f.http.calls
            shot("01-acknowledged-open-windows")
            turn("Offer both to Joe")
            until(lambda: len(rows()) == 2, seconds=20)
            question = rows()[-1]
            proof = json.loads(question["proof"])
            assert proof["kind"] == "question" and proof["display_event_id"] == display["event_id"]
            assert "joe@example.test" not in question["proof"] and "calendar_offer_question" not in js(
                "offerReplies.at(-1).timing"
            )
            assert js("offerReplies.at(-1).action_id===null&&offerReplies.at(-1).text.includes('Joe')")
            assert f.http.calls == before and len(f.model.contexts) == model_count
            shot("02-natural-recipient-clarification")
            mark(
                "complete-display-exact-source-and-focused-recipient-clarification",
                calendar_reads=1,
                model_calls_after_check=0,
                mail_writes_before_approval=0,
            )
            turn("joe@example.test")
            mail = review("gmail.send")
            action = mail["action_id"]
            payload = mail["arguments"]
            assert payload["to"] == "joe@example.test" and payload["subject"] == "Meeting time options"
            assert (
                "12:00 PM" in payload["body"]
                and "1:00 PM" in payload["body"]
                and "2:30 PM" in payload["body"]
                and "4:00 PM" in payload["body"]
            )
            assert day.isoformat() in payload["body"] and "Availability may have changed" in payload["body"]
            task = f.store.task(action)
            assert (
                task["state"] == "proposed"
                and task["args"]["calendar_offer"]["question_event_id"] == question["event_id"]
                and task["args"]["calendar_offer"]["display_event_id"] == display["event_id"]
            )
            assert f.http.calls == before and len(f.model.contexts) == model_count
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("document.querySelector('.action-payload').scrollIntoView({block:'start'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("03-mobile-exact-email-review")
            rpc("Emulation.clearDeviceMetricsOverride")
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"] == "verified", seconds=25)
            until(
                lambda: js(
                    "document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"
                ),
                seconds=20,
            )
            assert f.http.send_count == 1
            sent = f.http.parsed("sent1")
            assert (
                str(sent["To"]) == payload["to"]
                and str(sent["Subject"]) == payload["subject"]
                and sent.get_body().get_content().replace("\r\n", "\n").strip() == payload["body"]
            )
            assert not f.pilot.run_once() and not network.called
            shot("04-verified-reviewed-natural-offer")
            mark(
                "exact-address-answer-independent-owner-review-one-verified-fixture-send",
                mail_writes=1,
                normalized_mime_exact=True,
            )
            # A subsequent bare reference is not a new source or implicit resend.
            turn("Offer both to joe@example.test")
            until(
                lambda: js(
                    "offerReplies.at(-1).action_id===null&&offerReplies.at(-1).text.includes('Nothing was sent')"
                ),
                seconds=20,
            )
            assert f.http.send_count == 1 and len(f.model.contexts) == model_count
            mark("stale-reference-does-not-replay")
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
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

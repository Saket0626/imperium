"""Actual authenticated Chrome displayed Gmail read -> natural local reminder and separate approval."""

import argparse
from copy import deepcopy
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from hashlib import sha256
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot.google import GoogleConnector
from imperium.pilot import gmail_followup_reminder as reminder, studio_reminders
from test_pilot_local_review import LocalReviewTests
from test_pilot_studio_gmail_reply import source_message
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    root = Path(__file__).resolve().parents[1]
    paths = [
        "ops/test_voice_studio_gmail_followup_reminder.py",
        "prototype/tests/test_pilot_gmail_followup_reminder.py",
        "prototype/tests/test_pilot_studio_gmail_reply.py",
        "prototype/tests/test_pilot_gmail_reply_conversation.py",
        *[
            "prototype/imperium/pilot/" + name
            for name in (
                "studio_gmail_reply.py",
                "gmail_reply_conversation.py",
                "gmail_followup_reminder.py",
                "studio_reminders.py",
                "studio_calendar_offer.py",
                "studio_calendar_entry.py",
                "engine.py",
                "google.py",
                "store.py",
                "local_voice.py",
                "local_review.py",
                "revisions.py",
                "voice_conversation.py",
                "voice_lab/gmail-reply-panel.js",
                "voice_lab/index.html",
                "voice_lab/studio.js",
                "voice_lab/voice.js",
                "voice_lab/studio.css",
            )
        ],
    ]

    def hashes():
        return {p: sha256((root / p).read_bytes()).hexdigest() for p in paths}

    frozen = hashes()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "evidence": "Authenticated actual isolated Chrome Studio with disposable GoogleHTTP read and durable local follow-up reminder; no live reads/sends or physical audio.",
        "source_sha256": frozen,
        "stages": [],
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    f = LocalReviewTests()
    f.setUp()
    f.session.close()
    f.pilot.local_reminders_enabled = True
    studio_reminders.initialize(f.store)
    try:
        f.now = time.time()
        f.store.clock = time.time
        f.tokens.save("owner", f.tokens.load("owner") | {"expires_at": f.now + 3600})
        f.pilot.connector = lambda account: GoogleConnector(
            account, f.tokens, session=f.http, clock=time.time
        )
        f.http.messages["source1"] = source_message()
        f.model.plan = {"reply": "", "action": {"name": "gmail.read", "arguments": {"message_id": "source1"}}}
        with (
            patch("requests.Session.send", side_effect=AssertionError("real network request")) as network,
            room(f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-gmail-reminder-conversation-chrome-") as (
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
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.replyReviews=[];window.replies=[];window.details=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)replyReviews.push(v.review);if(v.type==='reply')replies.push(v);if(v.type==='studio-action-detail')details.push(v)}catch{}})"
            )

            def review(operation):
                until(
                    lambda: js(
                        f"replyReviews.some(r=>r.operation==={json.dumps(operation)})&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                    ),
                    seconds=25,
                )
                return js(f"replyReviews.filter(r=>r.operation==={json.dumps(operation)}).at(-1)")

            js(
                "document.getElementById('text').value='Read Gmail message source1.';document.getElementById('text').dispatchEvent(new Event('input'))"
            )
            click("#send")
            original = review("gmail.read")
            source = original["action_id"]
            assert f.store.task(source)["state"] == "proposed" and not f.http.calls
            click(".action-controls button.primary")
            until(lambda: f.store.task(source)["state"] == "verified", seconds=25)
            until(
                lambda: js(
                    "document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"
                ),
                seconds=20,
            )
            before = deepcopy(f.http.calls)
            model_count = len(f.model.contexts)
            assert len(before) == 1 and f.http.send_count == 0

            def display_count():
                with f.store.read_db() as db:
                    return db.execute(
                        "SELECT count(*) FROM activity WHERE account_id='owner' AND task_id=? AND event='gmail-read-displayed'",
                        (source,),
                    ).fetchone()[0]

            until(lambda: display_count() == 1, seconds=25)
            assert js(
                "document.querySelector('#studio-gmail-read-source')?.innerText.includes('reply@example.test')"
            )
            assert js(
                "document.querySelector('#studio-gmail-read-receipt')?.textContent.includes('Please confirm next week.')"
            )
            shot("01-verified-read-positively-displayed")

            def submit(text):
                js(
                    f"document.querySelector('#text').value={json.dumps(text)};document.querySelector('#text').dispatchEvent(new Event('input'))"
                )
                click("#send")

            def count():
                with f.store.read_db() as db:
                    return db.execute("SELECT count(*) FROM studio_reminders").fetchone()[0]

            first = "Remind me to reply to that email tomorrow"
            submit(first)
            until(
                lambda: js(f"replies.some(v=>v.text==={json.dumps(reminder.QUESTION_TIME_TOMORROW)})"),
                seconds=20,
            )

            def question():
                with f.store.read_db() as db:
                    return db.execute(
                        "SELECT t.event_id,t.state,m.created FROM local_voice_turns t JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.event_id AND m.role='user' WHERE m.content=?",
                        (first,),
                    ).fetchone()

            until(lambda: question() and question()["state"] == "displayed", seconds=20)
            q = question()
            future = (
                datetime.fromtimestamp(q["created"], ZoneInfo("America/Chicago")).date() + timedelta(days=1)
            ).isoformat()
            expected = (
                datetime.fromisoformat(future + "T15:00:00")
                .replace(tzinfo=ZoneInfo("America/Chicago"))
                .isoformat()
            )
            assert count() == 0 and f.http.calls == before and len(f.model.contexts) == model_count
            shot("02-positively-displayed-focused-time-question")
            submit("3 PM")
            proposal = review("reminder.create")
            action = proposal["action_id"]
            assert proposal["arguments"] == {
                "at": expected,
                "text": 'Reply to Gmail message "Schedule" (reply address: reply@example.test).',
            }
            task = f.store.task(action)
            assert (
                task["state"] == "proposed"
                and task["args"]["gmail_reminder_source"]["question_event_id"] == q["event_id"]
            )
            assert (
                task["args"]["gmail_reminder_source"]["positive_display"]
                and count() == 0
                and f.http.calls == before
            )
            assert len(f.model.contexts) == model_count and js("replies.at(-1).timing.model_ms===0")
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("document.getElementById('studio-action-region').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("03-mobile-exact-local-reminder-review")
            rpc("Emulation.clearDeviceMetricsOverride")
            mark(
                "positive exact Gmail read; one positively displayed time question; exact local date/time and literal subject/address separate review",
                model_calls_after_read=0,
                writes_before_approval=0,
            )
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"] == "verified", seconds=25)
            assert count() == 1
            with f.store.read_db() as db:
                schedule = db.execute(
                    "SELECT due_at,state FROM studio_reminders WHERE action_id=?", (action,)
                ).fetchone()
                assert (
                    schedule[0] == datetime.fromisoformat(expected).timestamp() and schedule[1] == "scheduled"
                )
            assert f.store.task(action)["result"]["notification"] == "local-visual-only"
            assert (
                not network.called
                and f.http.send_count == 0
                and f.http.calls == before
                and len(f.model.contexts) == model_count
            )
            shot("04-verified-local-reminder-receipt")
            mark(
                "one separately approved local follow-up reminder, no new Google read or send",
                local_schedule_count=1,
                fixture_gmail_send_count=0,
                notification="local-visual-only",
                mobile_no_horizontal_overflow=True,
            )
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
            assert js("!document.querySelector('#studio-gmail-read-source')")
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
        assert frozen == hashes(), "Source changed during browser run; repeat after shared edits settle"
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

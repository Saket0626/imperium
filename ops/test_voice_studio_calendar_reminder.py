"""Actual authenticated Chrome selected Calendar row -> separate exact local reminder."""

import argparse
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from test_pilot_studio_combined_day_plan import CombinedDayPlanTests, event
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    "ops/test_voice_studio_calendar_reminder.py",
    "prototype/tests/test_pilot_studio_calendar_reminder.py",
    *[
        "prototype/imperium/pilot/" + name
        for name in (
            "calendar_personal_event.py",
            "studio_calendar_reschedule.py",
            "studio_calendar_reminder.py",
            "studio_reminder_entry.py",
            "studio_reminders.py",
            "voice_lab/reminder-entry-panel.js",
            "studio_calendar_entry.py",
            "studio_combined_day_plan.py",
            "engine.py",
            "google.py",
            "store.py",
            "local_voice.py",
            "local_review.py",
            "voice_conversation.py",
            "revisions.py",
            "work_status.py",
            "voice_lab/calendar-entry.js",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
            "voice_lab/index.html",
            "voice_lab/studio.css",
        )
    ],
]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)

    def hashes():
        return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}

    frozen = hashes()
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "source_sha256": frozen,
        "evidence": "Actual isolated authenticated Studio; fixture primary Calendar list and durable separate local reminder; no physical hearing or live provider.",
        "stages": [],
    }

    def mark(stage, **values):
        report["stages"].append(stage)
        report.update(values)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    helper = CombinedDayPlanTests()
    helper.setUp()
    try:
        f = helper.f
        http = f.base.http
        target = http.events[("primary", "event-1")]
        target.update(
            organizer={"self": True},
            eventType="default",
            description="Keep exact description",
            start={"dateTime": "2026-11-16T13:00:00-06:00"},
            end={"dateTime": "2026-11-16T13:30:00-06:00"},
            extendedProperties={"private": {"unrelated": "keep"}},
        )
        neighbor = event("Calendar standup", "neighbor")
        neighbor.update(
            organizer={"self": True},
            eventType="default",
            start={"dateTime": "2026-11-16T14:00:00-06:00"},
            end={"dateTime": "2026-11-16T14:30:00-06:00"},
        )
        http.events[("primary", "neighbor")] = neighbor
        guest = event("Guest meeting", "guest")
        guest.update(organizer={"self": True}, attendees=[{"email": "guest@example.test"}])
        http.events[("primary", "guest")] = guest
        calendar_before = deepcopy(http.events)
        with f.store.read_db() as db:
            reminders_before = db.execute("SELECT count(*) FROM studio_reminders").fetchone()[0]
        f.session.close()
        before = deepcopy(http.calls)
        with (
            patch("requests.Session.send", side_effect=AssertionError("real HTTP")) as network,
            patch.object(f.base.model, "respond", side_effect=AssertionError("model called")) as model,
            room(f.base.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-selected-calendar-reminder-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ),
        ):
            rpc(
                "Page.addScriptToEvaluateOnNewDocument",
                source=f"Date.now=()=>{int(f.clock_owner.now * 1000)};",
            )
            rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!el('studio-onboarding').hidden"):
                click("#setup-skip")
            js("""el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.reviews=[];window.replies=[];window.details=[];window.wire=[];
            ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)reviews.push(v.review);if(v.type==='reply')replies.push(v);if(v.type==='studio-action-detail')details.push(v)}catch{}});
            const oldSend=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{wire.push(JSON.parse(raw))}catch{}return oldSend.call(this,raw)};""")
            js("el('text').value='Plan my day today';el('text').dispatchEvent(new Event('input'))")
            click("#send")

            def review(op):
                until(
                    lambda: js(
                        f"reviews.some(r=>r.operation==={json.dumps(op)})&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                    ),
                    seconds=25,
                )
                return js(f"reviews.filter(r=>r.operation==={json.dumps(op)}).at(-1)")

            source = review("calendar.list")["action_id"]
            assert http.calls == before and f.store.task(source)["state"] == "proposed"
            click(".action-controls button.primary")
            until(lambda: f.store.task(source)["state"] == "verified", seconds=25)
            until(lambda: js("!!document.querySelector('#studio-combined-day-plan')"), seconds=20)
            read_calls = deepcopy(http.calls)
            assert len(read_calls) - len(before) == 1 and http.patch_count == 0
            click('[data-workspace-destination="activity"]')
            until(
                lambda: js(
                    f"[...el('studio-tasks').querySelectorAll('li')].some(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(source)}))"
                ),
                seconds=25,
            )
            js(
                f"(()=>{{const r=[...el('studio-tasks').querySelectorAll('li')].find(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(source)}));const b=r.querySelector('.task-detail-toggle');if(b.getAttribute('aria-expanded')==='true')b.click();}})()"
            )
            js(
                f"(()=>{{const r=[...el('studio-tasks').querySelectorAll('li')].find(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(source)}));r.querySelector('.task-detail-toggle').click();}})()"
            )
            until(
                lambda: js(
                    "[...el('studio-tasks').querySelectorAll('button')].filter(b=>b.textContent==='Create reminder for this event').length===2"
                ),
                seconds=25,
            )
            source_view = js("details.filter(v=>v.detail?.calendar_reminder).at(-1).detail.calendar_reminder")
            assert {e["event_id"] for e in source_view["events"]} == {"event-1", "neighbor"}
            shot("01-exact-eligible-same-name-rows")

            def select():
                js(
                    "[...el('studio-tasks').querySelectorAll('button')].find(b=>b.textContent==='Create reminder for this event'&&b.parentElement.textContent.includes('13:00:00')).click()"
                )
                until(
                    lambda: js(
                        "!el('studio-reminder-entry-panel').hidden&&el('studio-reminder-entry-panel').innerText.includes('Selected event: Calendar standup')"
                    ),
                    seconds=15,
                )

            def panel_button(label):
                js(
                    f"[...el('studio-reminder-entry-panel').querySelectorAll('button')].find(b=>b.textContent==={json.dumps(label)}).click()"
                )

            def count():
                with f.store.read_db() as db:
                    return db.execute("SELECT count(*) FROM studio_reminders").fetchone()[0]

            select()
            fields = js(
                "(()=>{const p=el('studio-reminder-entry-panel');return {date:p.querySelector('input[type=date]').value,time:p.querySelector('input[type=time]').value,text:p.querySelector('textarea').value,readonly:p.querySelector('textarea').readOnly}})()"
            )
            assert fields == {"date": "2026-11-16", "time": "", "text": "Calendar standup", "readonly": False}
            assert count() == reminders_before and http.calls == read_calls
            panel_button("Cancel")
            until(lambda: js("el('studio-reminder-entry-panel').hidden"))
            assert count() == reminders_before
            select()
            panel_button("15 min before")
            assert js("el('studio-reminder-entry-panel').querySelector('input[type=time]').value") == "12:45"
            js(
                "(()=>{const x=el('studio-reminder-entry-panel').querySelector('textarea');x.value='Calendar standup — bring notes';x.dispatchEvent(new Event('input'));})()"
            )
            panel_button("Check time")
            until(
                lambda: js("el('studio-reminder-entry-panel').innerText.includes('Exact time for review')"),
                seconds=15,
            )
            assert "12:45" in js("el('studio-reminder-entry-panel').innerText")
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("el('studio-reminder-entry-panel').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("02-mobile-exact-offset-preview")
            rpc("Emulation.clearDeviceMetricsOverride")
            mark(
                "selected exact future event opens blank editable draft; explicit 15-minute offset and host wall-clock check; no schedule"
            )
            panel_button("Request exact review")
            r = review("reminder.create")
            action = r["action_id"]
            assert r["arguments"] == {
                "at": "2026-11-16T12:45:00-06:00",
                "text": "Calendar standup — bring notes",
            }
            assert count() == reminders_before and f.store.task(action)["state"] == "proposed"
            source_meta = f.store.task(action)["args"]["calendar_reminder_source"]
            assert source_meta["source_identity_digest"] == next(
                e["event_digest"] for e in source_view["events"] if e["event_id"] == "event-1"
            )
            shot("03-separate-approval")
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"] == "verified", seconds=25)
            assert count() == reminders_before + 1
            with f.store.read_db() as db:
                row = db.execute(
                    "SELECT due_at,state FROM studio_reminders WHERE action_id=?", (action,)
                ).fetchone()
                assert (
                    row[0] == datetime.fromisoformat("2026-11-16T12:45:00-06:00").timestamp()
                    and row[1] == "scheduled"
                )
            assert (
                http.calls == read_calls
                and http.events == calendar_before
                and not model.called
                and not network.called
            )
            assert f.store.task(action)["result"]["notification"] == "local-visual-only"
            shot("04-verified-local-reminder")
            mark(
                "separate approval creates exactly one local visual-only reminder; no Calendar read/write beyond original approved read",
                fixture_local_reminder_count=1,
                fixture_calendar_patch_count=0,
                other_events_unchanged=True,
                model_calls=0,
            )
            click("#leave")
            until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=15)
            assert js("el('studio-reminder-entry-panel').hidden")
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
        assert frozen == hashes(), "Source changed during pinned browser run"
        mark("closed", complete=True, owned_browser_closed=True, source_unchanged=True)
    finally:
        helper.doCleanups()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

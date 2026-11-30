"""Actual authenticated Chrome selected Calendar row -> reviewed exact conditional update."""

import argparse
from copy import deepcopy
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
    "ops/test_voice_studio_calendar_reschedule.py",
    "prototype/tests/test_pilot_studio_calendar_reschedule.py",
    *[
        "prototype/imperium/pilot/" + name
        for name in (
            "calendar_personal_event.py",
            "studio_calendar_reschedule.py",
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
        "evidence": "Actual isolated authenticated Studio; fixture primary Calendar list and conditional update/readback; no physical hearing or live provider.",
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
            extendedProperties={"private": {"unrelated": "keep"}},
        )
        neighbor = event("Calendar standup", "neighbor")
        neighbor.update(
            organizer={"self": True},
            eventType="default",
            start={"dateTime": "2026-11-16T10:00:00-06:00"},
            end={"dateTime": "2026-11-16T10:30:00-06:00"},
        )
        http.events[("primary", "neighbor")] = neighbor
        guest = event("Guest meeting", "guest")
        guest.update(organizer={"self": True}, attendees=[{"email": "guest@example.test"}])
        http.events[("primary", "guest")] = guest
        neighbor_before = deepcopy(neighbor)
        guest_before = deepcopy(guest)
        f.session.close()
        before = deepcopy(http.calls)
        with (
            patch("requests.Session.send", side_effect=AssertionError("real HTTP")) as network,
            patch.object(f.base.model, "respond", side_effect=AssertionError("model called")) as model,
            room(f.base.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-selected-calendar-update-chrome-") as (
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
                    "[...el('studio-tasks').querySelectorAll('button')].filter(b=>b.textContent==='Reschedule this event').length===2"
                ),
                seconds=25,
            )
            source_view = js(
                "details.filter(v=>v.detail?.calendar_reschedule).at(-1).detail.calendar_reschedule"
            )
            assert {e["event_id"] for e in source_view["events"]} == {"event-1", "neighbor"}
            shot("01-exact-eligible-same-name-rows")
            js(
                "[...el('studio-tasks').querySelectorAll('button')].find(b=>b.textContent==='Reschedule this event'&&b.parentElement.textContent.includes('09:00:00')).click()"
            )
            until(
                lambda: js(
                    "!el('studio-calendar-entry-panel').hidden&&el('studio-calendar-entry-panel').innerText.includes('Reschedule selected Calendar event')"
                ),
                seconds=15,
            )
            fields = js(
                "(()=>{const p=el('studio-calendar-entry-panel'),a=p.querySelectorAll('input');return {title:p.querySelector('textarea').value,readonly:p.querySelector('textarea').readOnly,start_date:a[0].value,start_clock:a[1].value,end_date:a[2].value,end_clock:a[3].value}})()"
            )
            assert fields == {
                "title": "Calendar standup",
                "readonly": True,
                "start_date": "2026-11-16",
                "start_clock": "",
                "end_date": "2026-11-16",
                "end_clock": "",
            }
            assert http.calls == read_calls and http.patch_count == 0
            shot("02-fixed-selected-event-new-clocks-blank")

            def set_times(start, end):
                js(
                    f"(()=>{{const a=el('studio-calendar-entry-panel').querySelectorAll('input');a[1].value={json.dumps(start)};a[3].value={json.dumps(end)};[a[1],a[3]].forEach(n=>n.dispatchEvent(new Event('input')));}})()"
                )

            def button(label):
                js(
                    f"[...el('studio-calendar-entry-panel').querySelectorAll('button')].find(b=>b.textContent==={json.dumps(label)}).click()"
                )

            def time_preview():
                button("Check times")
                until(
                    lambda: js(
                        "el('studio-calendar-entry-panel').innerText.includes('Exact event update for review')"
                    ),
                    seconds=15,
                )

            set_times("09:00", "09:30")
            time_preview()
            button("Request exact review")
            until(
                lambda: js("el('studio-calendar-entry-panel').innerText.includes('already has those times')"),
                seconds=10,
            )
            assert http.calls == read_calls and http.patch_count == 0
            button("Edit")
            set_times("13:15", "14:00")
            time_preview()
            js("el('text').value='Preserve my unsent draft';el('text').dispatchEvent(new Event('input'))")
            button("Request exact review")
            until(
                lambda: js("el('studio-calendar-entry-panel').innerText.includes('unsent chat draft')"),
                seconds=10,
            )
            assert js("el('text').value==='Preserve my unsent draft'") and http.calls == read_calls
            js("el('text').value='';el('text').dispatchEvent(new Event('input'))")
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("el('studio-calendar-entry-panel').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("03-mobile-exact-update-preview")
            rpc("Emulation.clearDeviceMetricsOverride")
            button("Request exact review")
            r = review("calendar.update")
            action = r["action_id"]
            expected = {
                "calendar_id": "primary",
                "event_id": "event-1",
                "etag": '"v1"',
                "summary": "Calendar standup",
                "start": "2026-11-16T13:15:00-06:00",
                "end": "2026-11-16T14:00:00-06:00",
                "timezone": "America/Chicago",
                "attendees": [],
                "send_updates": "none",
            }
            assert (
                r["arguments"] == expected
                and f.store.task(action)["state"] == "proposed"
                and http.calls == read_calls
            )
            assert js(
                "replies.at(-1).timing.model_ms===0&&el('thread').textContent.includes('Reschedule the selected Calendar event')&&!el('thread').textContent.includes('event_digest')"
            )
            shot("04-separate-exact-identity-and-time-review")
            mark(
                "actual reviewed Calendar page and exact same-name row selection; blank clocks, no-op and unsent composer preserved",
                calendar_reads_before_update=1,
                provider_writes_before_approval=0,
            )
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"] == "verified", seconds=25)
            until(
                lambda: js(
                    "document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"
                ),
                seconds=20,
            )
            saved = http.events[("primary", "event-1")]
            assert (
                saved["start"]["dateTime"] == expected["start"]
                and saved["end"]["dateTime"] == expected["end"]
            )
            assert (
                saved["summary"] == expected["summary"]
                and saved["description"] == "Keep exact description"
                and saved["extendedProperties"]["private"]["unrelated"] == "keep"
            )
            assert (
                http.events[("primary", "neighbor")] == neighbor_before
                and http.events[("primary", "guest")] == guest_before
            )
            writes = [v for v in http.calls if v[0] == "PATCH"]
            assert (
                len(writes) == 1
                and writes[0][2]["headers"]["If-Match"] == '"v1"'
                and writes[0][2]["params"] == {"sendUpdates": "none"}
            )
            assert "attendees" not in writes[0][2]["json"] and "description" not in writes[0][2]["json"]
            assert (
                http.calls[-1][0] == "GET"
                and http.calls[-1][1].endswith("/event-1")
                and not model.called
                and not network.called
            )
            assert not f.base.pilot.run_once() and http.patch_count == 1
            shot("05-verified-exact-conditional-update")
            mark(
                "one separately approved conditional PATCH and independent exact readback; neighbor and guest event untouched",
                fixture_calendar_patch_count=1,
                model_calls=0,
                other_events_unchanged=True,
                mobile_no_horizontal_overflow=True,
            )
            click("#leave")
            until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=15)
            assert js("el('studio-calendar-entry-panel').hidden")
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

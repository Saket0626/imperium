"""Actual authenticated Studio combined daily plan; disposable Google read only."""

import argparse
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from test_pilot_studio_local_plan import StudioLocalPlanTests
from test_pilot_studio_reminder_series import FIELDS
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    "ops/test_voice_studio_combined_day_plan.py",
    "prototype/tests/test_pilot_studio_combined_day_plan.py",
    *[
        "prototype/imperium/pilot/" + name
        for name in (
            "studio_combined_day_plan.py",
            "studio_local_checklist.py",
            "studio_reminders.py",
            "studio_reminder_series.py",
            "calendar_plan.py",
            "receipts.py",
            "google.py",
            "engine.py",
            "store.py",
            "local_voice.py",
            "local_review.py",
            "voice_conversation.py",
            "voice_lab/index.html",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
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
        "evidence": "Actual authenticated Chrome Studio with disposable GoogleHTTP Calendar and reviewed local checklist/reminder records; no physical hearing or live provider access.",
        "stages": [],
    }

    def mark(stage, **values):
        report["stages"].append(stage)
        report.update(values)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    helper = StudioLocalPlanTests()
    helper.setUp()
    try:
        f = helper.owner()
        f.rejoin(now=int(time.time()))
        f.base.tokens.save("owner", f.base.tokens.load("owner") | {"expires_at": f.clock_owner.now + 3600})
        zone = ZoneInfo("America/Chicago")
        day = datetime.fromtimestamp(f.clock_owner.now, zone).date() + timedelta(days=1)
        tomorrow = day.isoformat()
        helper.create_checklist("Submit project report", tomorrow)
        helper.create_checklist("Private completed item", tomorrow, completed=True)
        helper.create_checklist("Following day task", (day + timedelta(days=1)).isoformat())
        reminder_time = datetime.fromisoformat(tomorrow + "T11:30:00").replace(tzinfo=zone).isoformat()
        helper.fixture.one_time(f, reminder_time, "Call the local team")
        f.create(
            FIELDS
            | {
                "text": "Daily review routine",
                "start_date": tomorrow,
                "end_date": (day + timedelta(days=1)).isoformat(),
            }
        )
        start = datetime.fromisoformat(tomorrow + "T09:00:00").replace(tzinfo=zone)
        f.base.http.events[("primary", "fixture-standup")] = {
            "id": "fixture-standup",
            "etag": '"v1"',
            "summary": "Morning standup",
            "status": "confirmed",
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": (start + timedelta(minutes=30)).isoformat()},
        }
        f.session.close()
        before = deepcopy(f.base.http.calls)
        model_count = len(f.base.model.contexts)

        def local_snapshot():
            return {
                k: v
                for k, v in helper.snapshot().items()
                if k
                in {
                    "checklist",
                    "studio_reminder_series",
                    "studio_reminder_series_occurrences",
                    "studio_reminder_series_events",
                    "studio_reminders",
                    "studio_reminder_snoozes",
                    "memories",
                    "schedules",
                }
            }

        stable = local_snapshot()
        with (
            patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as network,
            room(f.base.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-combined-plan-chrome-") as (rpc, js, click, shot),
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
                "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.dayReviews=[];window.dayReplies=[];window.dayResults=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)dayReviews.push(v.review);if(v.type==='reply')dayReplies.push(v);if(v.type==='local-review-result')dayResults.push(v)}catch{}})"
            )
            js("el('text').value='Plan my day tomorrow.';el('text').dispatchEvent(new Event('input'))")
            click("#send")
            until(
                lambda: js(
                    "dayReviews.some(r=>r.operation==='calendar.list')&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                ),
                seconds=25,
            )
            review = js("dayReviews.filter(r=>r.operation==='calendar.list').at(-1)")
            action = review["action_id"]
            expected_low = datetime.combine(day, datetime.min.time(), tzinfo=zone).isoformat()
            expected_high = datetime.combine(
                day + timedelta(days=1), datetime.min.time(), tzinfo=zone
            ).isoformat()
            assert review["arguments"] == {
                "calendar_id": "primary",
                "time_min": expected_low,
                "time_max": expected_high,
            }
            assert (
                f.store.task(action)["state"] == "proposed"
                and f.base.http.calls == before
                and len(f.base.model.contexts) == model_count
            )
            assert not js("!!document.querySelector('#studio-combined-day-plan')")
            shot("01-exact-reviewed-day-window")
            mark(
                "natural request resolves owner-local tomorrow and proposes exact primary Calendar read",
                date=tomorrow,
                provider_calls_before_approval=0,
                model_calls_after_setup=0,
            )
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"] == "verified", seconds=25)
            until(lambda: js("!!document.querySelector('#studio-combined-day-plan')"), seconds=25)
            view = js(
                "dayResults.filter(v=>v.activity?.combined_day_plan_view).at(-1).activity.combined_day_plan_view"
            )
            assert view["day"] == tomorrow and view["calendar"]["state"] == "complete", view
            assert (
                "Morning standup" in view["calendar"]["summary"]
                and "doesn't establish your availability" in view["calendar"]["summary"]
            )
            assert (
                "Submit project report" in view["local"]["checklist"]
                and "Private completed item" not in view["local"]["checklist"]
            )
            assert "Following day task" not in view["local"]["checklist"]
            assert (
                "Call the local team" in view["local"]["reminders"]
                and "Daily review routine" in view["local"]["reminders"]
            )
            assert js(
                "document.querySelector('#studio-combined-day-plan').innerText.includes('No work was scheduled')"
            )
            assert (
                len(f.base.http.calls) - len(before) == 1
                and f.base.http.calls[-1][0] == "GET"
                and f.base.http.create_count == 0
            )
            assert local_snapshot() == stable and not network.called
            js("document.querySelector('#studio-combined-day-plan').scrollIntoView({block:'start'})")
            shot("02-combined-day-plan")
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("document.querySelector('#studio-combined-day-plan').scrollIntoView({block:'start'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("03-mobile-combined-day-plan")
            rpc("Emulation.clearDeviceMetricsOverride")
            mark(
                "verified Calendar page plus local checklist and one-time and recurring reminder snapshot",
                calendar_reads=1,
                calendar_writes=0,
                local_records_unchanged=True,
                provenance_separate=True,
                mobile_no_horizontal_overflow=True,
            )
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
            assert not js("!!document.querySelector('#studio-combined-day-plan')")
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

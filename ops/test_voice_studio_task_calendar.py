"""Actual authenticated Chrome current Google task -> separate reviewed Calendar event."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
import requests
from test_pilot_studio_task_calendar import TaskCalendarTests, READ, ARGS, EVENT
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
PATHS = ["ops/test_voice_studio_task_calendar.py", "prototype/tests/test_pilot_studio_task_calendar.py"] + [
    "prototype/imperium/pilot/" + p
    for p in (
        "studio_task_calendar.py",
        "studio_calendar_entry.py",
        "google_tasks_provider.py",
        "google.py",
        "store.py",
        "engine.py",
        "local_voice.py",
        "local_review.py",
        "voice_conversation.py",
        "revisions.py",
        "voice_lab/studio.js",
        "voice_lab/voice.js",
        "voice_lab/calendar-entry.js",
        "voice_lab/index.html",
        "voice_lab/studio.css",
    )
]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)

    def hashes():
        return {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in PATHS}

    pinned = hashes()
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "source_sha256": pinned,
        "stages": [],
        "evidence": "Actual authenticated Chrome plus disposable Google Tasks loopback and Calendar fixture. No real provider.",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = TaskCalendarTests()
    f.setUp()
    f.f.session.close()
    send0 = requests.Session.send

    def loopback(s, request, *args, **kwargs):
        u = urlsplit(request.url)
        if u.scheme != "http" or u.hostname != "127.0.0.1":
            raise AssertionError("unexpected real HTTP")
        return send0(s, request, *args, **kwargs)

    try:
        before = deepcopy(f.f.http.calls)
        with (
            f.server() as tasks,
            patch.object(requests.Session, "send", loopback),
            patch.object(f.f.model, "respond", side_effect=AssertionError("model called")),
            room(f.f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-task-calendar-chrome-") as (rpc, js, click, shot),
        ):
            rpc(
                "Page.addScriptToEvaluateOnNewDocument", source=f"Date.now=()=>{int(f.store.clock() * 1000)};"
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
            js(
                "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.reviews=[];window.details=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)reviews.push(v.review);if(v.type==='studio-action-detail')details.push(v)}catch{}})"
            )

            def review(op):
                until(
                    lambda: js(
                        f"reviews.some(r=>r.operation==={json.dumps(op)})&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                    ),
                    seconds=25,
                )
                return js(f"reviews.filter(r=>r.operation==={json.dumps(op)}).at(-1)")

            js(f"el('text').value={json.dumps(READ)};el('text').dispatchEvent(new Event('input'))")
            click("#send")
            source = review("tasks.tasks.list")["action_id"]
            assert not tasks.calls and f.f.http.calls == before
            click(".action-controls button.primary")
            until(lambda: f.store.task(source)["state"] == "verified", seconds=25)
            until(lambda: js("studioActionReview?.terminal==='verified'&&!pending"), seconds=20)
            until(
                lambda: lab.local_review_worker is None or not lab.local_review_worker.is_alive(), seconds=20
            )
            assert len(tasks.calls) == 5 and f.f.http.calls == before
            task_calls = deepcopy(tasks.calls)
            click('[data-workspace-destination="activity"]')
            match = f"[...el('studio-tasks').querySelectorAll('li')].find(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(source)}))"
            until(
                lambda: js(
                    f"(()=>{{const r={match};return r?.querySelector('.task-state')?.dataset.state==='verified'&&!!r.querySelector('.task-detail-toggle')}})()"
                ),
                seconds=25,
            )
            for attempt in range(3):
                js(
                    f"(()=>{{const r={match};const b=r?.querySelector('.task-detail-toggle');if(b?.getAttribute('aria-expanded')==='true')b.click();}})()"
                )
                js(f"({match})?.querySelector('.task-detail-toggle').click()")
                try:
                    until(
                        lambda: js(
                            "[...el('studio-tasks').querySelectorAll('button')].filter(b=>b.textContent==='Create Calendar event').length===2"
                        ),
                        seconds=4,
                    )
                    break
                except TimeoutError:
                    pass
            else:
                raise AssertionError("exact selected task rows unavailable")
            assert js(
                "details.filter(v=>v.detail?.task_calendar).at(-1).detail.task_calendar.tasks.length===2"
            )
            js(
                "[...el('studio-tasks').querySelectorAll('button')].find(b=>b.textContent==='Create Calendar event'&&b.parentElement.innerText.includes('Task_1')).click()"
            )
            panel = "#studio-calendar-entry-panel"
            until(lambda: js(f"!!document.querySelector('{panel} textarea')"))
            assert js(
                f"(()=>{{const e=[...document.querySelectorAll('{panel} textarea,{panel} input')];return e.map(x=>x.value).join('|')==='Project review|2026-11-17||2026-11-17|'}})()"
            )
            assert f.f.http.calls == before and tasks.calls == task_calls
            shot("01-current-task-title-and-date-no-clocks")
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("el('studio-calendar-entry-panel').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("02-mobile-edit-blank-times")
            rpc("Emulation.clearDeviceMetricsOverride")
            fields = [EVENT["summary"], "2026-11-17", "13:00", "2026-11-17", "14:00"]
            js(
                f"[...document.querySelectorAll('{panel} textarea,{panel} input')].forEach((e,i)=>{{e.value={json.dumps(fields)}[i];e.dispatchEvent(new Event('input',{{bubbles:true}}))}})"
            )
            js(
                f"[...document.querySelectorAll('{panel} button')].find(b=>b.textContent==='Check times').click()"
            )
            until(
                lambda: js(
                    f"[...document.querySelectorAll('{panel} button')].some(b=>b.textContent==='Request exact review')"
                )
            )
            assert f.f.http.calls == before and tasks.calls == task_calls
            js(
                f"[...document.querySelectorAll('{panel} button')].find(b=>b.textContent==='Request exact review').click()"
            )
            r = review("calendar.create")
            a = r["action_id"]
            assert (
                r["arguments"] == ARGS
                and f.store.task(a)["args"]["task_calendar_source"]["source_action_id"] == source
            )
            assert (
                f.store.task(a)["state"] == "proposed"
                and f.f.http.calls == before
                and tasks.calls == task_calls
            )
            mark(
                "verified complete same-title task page, exact source row, editable title/date only, no times inferred, separate exact review"
            )
            shot("03-separate-calendar-review")
            click(".action-controls button.primary")
            until(lambda: f.store.task(a)["state"] == "verified", seconds=25)
            item = f.f.http.events[("primary", f.store.task(a)["result"]["external_id"])]
            assert (item["summary"], item["start"]["dateTime"], item["end"]["dateTime"]) == (
                EVENT["summary"],
                EVENT["start"],
                EVENT["end"],
            ) and not item.get("attendees")
            assert f.f.http.create_count == 1 and f.f.http.send_count == 0 and tasks.calls == task_calls
            until(lambda: js("studioActionReview?.terminal==='verified'&&!pending"), seconds=20)
            shot("04-verified-event-task-unchanged")
            mark(
                "one independent verified Calendar create, zero Tasks mutation",
                fixture_calendar_create_count=1,
                fixture_tasks_mutation_count=0,
                mobile_no_horizontal_overflow=True,
            )
            click("#leave")
            until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
        owned = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(owned) == 1 and owned[0]["verified_closed"] and owned[0]["body_state"] == "completed"
        assert hashes() == pinned
        mark("closed", complete=True, source_unchanged=True, owned_browser_closed=True)
    finally:
        f.doCleanups()
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))

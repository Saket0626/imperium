"""Actual authenticated Chrome selected Google task -> separate exact local reminder."""

import argparse
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
import requests
from test_pilot_studio_task_calendar import TaskCalendarTests, READ
from test_pilot_studio_task_reminder import AT, LITERAL
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from imperium.pilot.studio_calendar_offer import _hash
import test_pilot_google_tasks_provider as fx

ROOT = Path(__file__).resolve().parents[1]
PATHS = ["ops/test_voice_studio_task_reminder.py", "prototype/tests/test_pilot_studio_task_reminder.py"] + [
    "prototype/imperium/pilot/" + p
    for p in (
        "studio_task_reminder.py",
        "studio_task_calendar.py",
        "studio_reminders.py",
        "studio_reminder_entry.py",
        "google_tasks_provider.py",
        "google_tasks_connection.py",
        "privacy.py",
        "store.py",
        "engine.py",
        "local_voice.py",
        "local_review.py",
        "voice_conversation.py",
        "revisions.py",
        "voice_lab/studio.js",
        "voice_lab/voice.js",
        "voice_lab/calendar-entry.js",
        "voice_lab/reminder-entry-panel.js",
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
        "evidence": "Actual authenticated Chrome, disposable loopback Google Tasks GET and local SQLite. No physical handset or live provider.",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = TaskCalendarTests()
    f.setUp()
    f.f.session.close()
    f.f.pilot.local_reminders_enabled = True
    f.f.pilot.connector = None
    f.f.pilot.local_token_store = None
    send0 = requests.Session.send

    def loopback(s, request, *args, **kwargs):
        u = urlsplit(request.url)
        if u.scheme != "http" or u.hostname != "127.0.0.1":
            raise AssertionError("unexpected real HTTP")
        return send0(s, request, *args, **kwargs)

    def rows():
        with f.store.read_db() as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_reminders'"
            ).fetchone():
                return []
            return [dict(r) for r in db.execute("SELECT * FROM studio_reminders")]

    try:
        before = deepcopy(f.f.http.calls)
        with (
            f.server() as tasks,
            patch.object(requests.Session, "send", loopback),
            patch.object(f.f.model, "respond", side_effect=AssertionError("model called")) as model,
            room(f.f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-task-reminder-chrome-") as (rpc, js, click, shot),
        ):
            rpc(
                "Page.addScriptToEvaluateOnNewDocument", source=f"Date.now=()=>{int(f.store.clock() * 1000)};"
            )
            rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
            until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"), seconds=25)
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
            saved = deepcopy(f.store.task(source)["result"])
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
            for _ in range(3):
                js(
                    f"(()=>{{const r={match};const b=r?.querySelector('.task-detail-toggle');if(b?.getAttribute('aria-expanded')==='true')b.click();}})()"
                )
                js(f"({match})?.querySelector('.task-detail-toggle').click()")
                try:
                    until(
                        lambda: js(
                            "[...el('studio-tasks').querySelectorAll('button')].filter(b=>b.textContent==='Set local reminder').length===2"
                        ),
                        seconds=4,
                    )
                    break
                except TimeoutError:
                    pass
            else:
                raise AssertionError("exact selected task rows unavailable")
            assert js(
                "![...el('studio-tasks').querySelectorAll('button')].some(b=>b.textContent==='Create Calendar event')"
            )
            view = js("details.filter(v=>v.detail?.task_reminder).at(-1).detail.task_reminder")
            assert [r["task_id"] for r in view["tasks"]] == ["Task_1", "Task_2"]
            mark("independent verified two same-title exact Task rows; only local reminder capability")

            def select(task):
                js(
                    f"[...el('studio-tasks').querySelectorAll('button')].find(b=>b.textContent==='Set local reminder'&&b.parentElement.innerText.includes({json.dumps(task)})).click()"
                )
                until(
                    lambda: js(
                        "!el('studio-reminder-entry-panel').hidden&&el('studio-reminder-entry-panel').innerText.includes('Selected Google task: Project review')"
                    )
                )

            def fields():
                return js(
                    "(()=>{const p=el('studio-reminder-entry-panel');return {date:p.querySelector('input[type=date]').value,time:p.querySelector('input[type=time]').value,text:p.querySelector('textarea').value,readonly:p.querySelector('textarea').readOnly}})()"
                )

            def panel_button(label):
                js(
                    f"[...el('studio-reminder-entry-panel').querySelectorAll('button')].find(b=>b.textContent==={json.dumps(label)}).click()"
                )

            select("Task_1")
            assert (
                fields() == {"date": "2026-11-17", "time": "", "text": "Project review", "readonly": False}
                and rows() == []
            )
            shot("01-first-selected-date-suggestion-no-clock")
            panel_button("Cancel")
            until(lambda: js("el('studio-reminder-entry-panel').hidden"))
            assert rows() == []
            select("Task_2")
            assert (
                fields() == {"date": "", "time": "", "text": "Project review", "readonly": False}
                and rows() == []
            )
            js(
                "(()=>{const p=el('studio-reminder-entry-panel');const fields=[p.querySelector('input[type=date]'),p.querySelector('input[type=time]'),p.querySelector('textarea')];const values="
                + json.dumps(["2026-11-17", "13:00", LITERAL])
                + ";fields.forEach((x,i)=>{x.value=values[i];x.dispatchEvent(new Event('input',{bubbles:true}));})})()"
            )
            panel_button("Check time")
            until(
                lambda: js("el('studio-reminder-entry-panel').innerText.includes('Exact time for review')"),
                seconds=15,
            )
            ui = js("el('studio-reminder-entry-panel').innerText")
            assert "America/Chicago" in ui and "13:00" in ui and "19:00:00" in ui and rows() == []
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("el('studio-reminder-entry-panel').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("02-mobile-explicit-exact-time")
            rpc("Emulation.clearDeviceMetricsOverride")
            mark(
                "first due date suggestion and blank clock, cancel no effect; second same-title task no date guess; explicit future date/clock/literal and host timezone check"
            )
            panel_button("Request exact review")
            r = review("reminder.create")
            a = r["action_id"]
            assert r["arguments"] == {"at": AT, "text": LITERAL}
            meta = f.store.task(a)["args"]["task_reminder_source"]
            assert (
                meta["source_action_id"] == source
                and meta["source_task_digest"] == view["tasks"][1]["task_digest"]
            )
            assert meta["source_identity_digest"] == _hash([_hash(fx.SUBJECT), _hash(fx.LIST), "Task_2"])
            assert rows() == [] and f.store.task(a)["state"] == "proposed" and tasks.calls == task_calls
            shot("03-separate-exact-review")
            click(".action-controls button.primary")
            until(lambda: f.store.task(a)["state"] == "verified", seconds=25)
            assert (
                len(rows()) == 1
                and rows()[0]["action_id"] == a
                and rows()[0]["due_at"] == datetime.fromisoformat(AT).timestamp()
                and rows()[0]["state"] == "scheduled"
            )
            assert f.store.task(a)["result"]["notification"] == "local-visual-only"
            assert (
                f.store.task(source)["result"] == saved
                and tasks.calls == task_calls
                and f.f.http.calls == before
                and not model.called
            )
            f.f.assert_no_carrier()
            until(lambda: js("studioActionReview?.terminal==='verified'&&!pending"), seconds=20)
            shot("04-verified-local-reminder")
            mark(
                "one separately approved exact durable local visual schedule for second task; source immutable, no provider mutation or second read",
                fixture_local_reminder_count=1,
                fixture_task_get_count=5,
                fixture_task_mutations=0,
                fixture_calendar_calls=0,
                model_calls=0,
                mobile_no_horizontal_overflow=True,
            )
            click("#leave")
            until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
            assert js("el('studio-reminder-entry-panel').hidden")
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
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

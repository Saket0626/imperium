"""Actual authenticated Chrome selected Calendar event → separate Google task review."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
import requests
from imperium.pilot import studio_tasks_create as host
from test_pilot_studio_calendar_task import CalendarTaskTests, ARGS
from test_pilot_google_tasks_create import TASK
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ["ops/test_voice_studio_calendar_task.py", "prototype/tests/test_pilot_studio_calendar_task.py"] + [
    "prototype/imperium/pilot/" + p
    for p in (
        "studio_calendar_task.py",
        "studio_tasks_create.py",
        "studio_calendar_reminder.py",
        "studio_calendar_reschedule.py",
        "google_tasks_create_provider.py",
        "google_tasks_create_journal.py",
        "tasks_create_admission.py",
        "store.py",
        "engine.py",
        "local_voice.py",
        "local_review.py",
        "revisions.py",
        "voice_conversation.py",
        "voice_lab/studio.js",
        "voice_lab/voice.js",
        "voice_lab/tasks-create-entry-panel.js",
        "voice_lab/index.html",
        "voice_lab/studio.css",
    )
]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)

    def hashes():
        return {x: sha256((ROOT / x).read_bytes()).hexdigest() for x in SOURCES}

    pinned = hashes()
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "source_sha256": pinned,
        "stages": [],
        "evidence": "Actual authenticated Chrome with disposable Calendar state and actual loopback Google Tasks HTTP; no real provider.",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = CalendarTaskTests()
    f.setUp()
    f.f.session.close()
    base = host._approval

    def observe(*args):
        r = base(*args)
        f.provider.approval = r
        return r

    send0 = requests.Session.send

    def loopback_only(s, request, *args, **kwargs):
        u = urlsplit(request.url)
        if u.scheme != "http" or u.hostname != "127.0.0.1":
            raise AssertionError("unexpected real network")
        return send0(s, request, *args, **kwargs)

    try:
        before = deepcopy(f.h.http.calls)
        calendar_before = deepcopy(f.h.http.events)
        with (
            f.provider.server(),
            patch.object(host, "_approval", side_effect=observe),
            patch.object(requests.Session, "send", loopback_only),
            patch.object(f.f.base.model, "respond", side_effect=AssertionError("model called")),
            room(f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-calendar-task-chrome-") as (rpc, js, click, shot),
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

            js("el('text').value='Plan my day today';el('text').dispatchEvent(new Event('input'))")
            click("#send")
            source = review("calendar.list")["action_id"]
            assert f.h.http.calls == before
            click(".action-controls button.primary")
            until(lambda: f.store.task(source)["state"] == "verified", seconds=25)
            until(lambda: js("studioActionReview?.terminal==='verified'&&!pending"), seconds=20)
            until(
                lambda: lab.local_review_worker is None or not lab.local_review_worker.is_alive(), seconds=20
            )
            assert len(f.h.http.calls) == len(before) + 1 and not f.provider.calls
            read_calls = deepcopy(f.h.http.calls)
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
                            "[...el('studio-tasks').querySelectorAll('button')].filter(b=>b.textContent==='Create Google task').length===2"
                        ),
                        seconds=4,
                    )
                    break
                except TimeoutError:
                    pass
            else:
                raise AssertionError("exact current Calendar source task controls absent")
            assert js(
                "details.filter(v=>v.detail?.calendar_task).at(-1).detail.calendar_task.events.length===2"
            )
            js(
                "[...el('studio-tasks').querySelectorAll('button')].find(b=>b.textContent==='Create Google task'&&b.parentElement.innerText.includes('T13:00:00')).click()"
            )
            panel = "#studio-tasks-create-entry-panel"
            until(lambda: js(f"!!document.querySelector('{panel} select')"))
            assert js(
                f"document.querySelector('{panel} select').value===''&&document.querySelector('{panel} textarea').value==='Calendar standup'&&document.querySelector('{panel} input[type=date]').value===''&&el('studio-tasks-create-entry-panel').innerText.includes('T13:00:00')"
            )
            assert not f.provider.calls and f.h.http.calls == read_calls
            shot("01-selected-event-blank-due-and-list")
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("el('studio-tasks-create-entry-panel').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("02-mobile-exact-edit")
            rpc("Emulation.clearDeviceMetricsOverride")
            js(
                f"(()=>{{const p=document.querySelector('{panel}'),s=p.querySelector('select'),t=p.querySelector('textarea'),d=p.querySelector('input[type=date]');s.value={json.dumps(ARGS['tasklist_id'])};t.value={json.dumps(ARGS['title'])};d.value={json.dumps(ARGS['due_date'])};for(const e of [s,t,d]) e.dispatchEvent(new Event('input',{{bubbles:true}}));}})()"
            )
            js(
                f"[...document.querySelectorAll('{panel} button')].find(b=>b.textContent==='Preview exact task').click()"
            )
            until(
                lambda: js(
                    f"[...document.querySelectorAll('{panel} button')].some(b=>b.textContent==='Request exact review')"
                )
            )
            js(
                f"[...document.querySelectorAll('{panel} button')].find(b=>b.textContent==='Request exact review').click()"
            )
            r = review("tasks.task.create")
            a = r["action_id"]
            assert (
                r["arguments"] == ARGS
                and f.store.task(a)["args"]["calendar_task_source"]["source_action_id"] == source
            )
            assert (
                not f.provider.calls
                and f.h.http.calls == read_calls
                and f.store.task(a)["state"] == "proposed"
            )
            mark(
                "explicit source row, editable literal title, blank optional due, exact list choice and separate review; no provider write before approval"
            )
            shot("03-separate-exact-reviewed-task")
            click(".action-controls button.primary")
            until(lambda: f.store.task(a)["state"] == "verified", seconds=25)
            assert (
                f.provider.methods() == ["GET", "GET", "POST", "GET", "GET", "GET"]
                and f.provider.created[TASK]["title"] == ARGS["title"]
                and f.provider.created[TASK]["due"] == ARGS["due_date"] + "T00:00:00.000Z"
            )
            assert f.h.http.calls == read_calls and f.h.http.events == calendar_before
            until(lambda: js("studioActionReview?.terminal==='verified'&&!pending"), seconds=20)
            shot("04-verified-task-result")
            mark(
                "one exact task POST, independent GET and unchanged Calendar same-title neighbor",
                fixture_task_post_count=1,
                calendar_mutations=0,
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

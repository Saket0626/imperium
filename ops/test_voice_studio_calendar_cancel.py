"""Actual authenticated Chrome selected exact owner-created Calendar removal and GET-only recovery."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from test_pilot_studio_calendar_cancel import CalendarCancellationTests
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
PATHS = [
    "ops/test_voice_studio_calendar_cancel.py",
    "prototype/tests/test_pilot_studio_calendar_cancel.py",
    "prototype/tests/test_pilot_calendar_cancel_provider.py",
] + [
    "prototype/imperium/pilot/" + x
    for x in (
        "calendar_cancel_provider.py",
        "studio_calendar_cancel.py",
        "studio_calendar_reschedule.py",
        "calendar_personal_event.py",
        "google.py",
        "engine.py",
        "store.py",
        "local_voice.py",
        "local_review.py",
        "studio_activity.py",
        "studio_state.py",
        "work_status.py",
        "revisions.py",
        "voice_conversation.py",
        "voice_lab/index.html",
        "voice_lab/studio.js",
        "voice_lab/voice.js",
        "voice_lab/calendar-cancel-panel.js",
        "voice_lab/studio.css",
    )
]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)

    def hashes():
        return {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in PATHS}

    frozen = hashes()
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "source_sha256": frozen,
        "stages": [],
        "evidence": "Actual authenticated Chrome, fixture exact verified owner-created Calendar event; no live provider actions.",
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with browser(chrome, output, profile_prefix="vance-calendar-cancel-chrome-") as (rpc, js, click, shot):
        for mode in ("verified", "uncertain"):
            f = CalendarCancellationTests()
            f.setUp()
            f.f.session.close()
            try:
                store = f.f.store
                http = f.f.http
                with (
                    patch("requests.Session.send", side_effect=AssertionError("real network")),
                    patch.object(f.f.model, "respond", side_effect=AssertionError("model called")),
                    room(f.f.pilot) as lab,
                ):
                    rpc(
                        "Page.addScriptToEvaluateOnNewDocument", source=f"Date.now=()=>{int(f.f.now * 1000)};"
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
                        "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.reviews=[];window.details=[];window.replies=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)reviews.push(v.review);if(v.type==='studio-action-detail')details.push(v);if(v.type==='reply')replies.push(v);}catch{}})"
                    )

                    def submit(text):
                        js(
                            f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input'))"
                        )
                        click("#send")

                    def review(op):
                        until(
                            lambda: js(
                                f"reviews.some(r=>r.operation==={json.dumps(op)})&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                            ),
                            seconds=25,
                        )
                        return js(f"reviews.filter(r=>r.operation==={json.dumps(op)}).at(-1)")

                    def detail(action, expected_state, control_text):
                        until(
                            lambda: lab.local_review_worker is None or not lab.local_review_worker.is_alive(),
                            seconds=20,
                        )
                        click('[data-workspace-destination="activity"]')
                        match = f"[...el('studio-tasks').querySelectorAll('li')].find(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(action)}))"
                        ready = f"(()=>{{const r={match};return r?.querySelector('.task-state')?.dataset.state==={json.dumps(expected_state)}&&!!r.querySelector('.task-detail-toggle')}})()"
                        until(lambda: js(ready), seconds=20)
                        predicate = f"[...el('studio-tasks').querySelectorAll('button')].some(b=>b.textContent==={json.dumps(control_text)})"
                        # A delayed Activity refresh may retire a previously selected row.
                        # Reopen explicitly after the terminal worker and exact row settle.
                        for attempt in range(3):
                            js(
                                f"(()=>{{const r={match};const b=r?.querySelector('.task-detail-toggle');if(b?.getAttribute('aria-expanded')==='true')b.click();}})()"
                            )
                            if not js(
                                f"(()=>{{const r={match};const b=r?.querySelector('.task-detail-toggle');if(!b)return false;b.click();return true;}})()"
                            ):
                                continue
                            try:
                                until(lambda: js(predicate), seconds=4)
                                return
                            except TimeoutError:
                                pass
                        diagnostic = js(
                            f"({{row:({match})?.innerText,binding:calendarEntryBinding(),detail:details.filter(v=>v.action_id==={json.dumps(action)}).at(-1),review:studioActionReview,hidden:document.hidden,pending,generation,companyScope}})"
                        )
                        (output / ("detail-" + mode + ".json")).write_text(
                            json.dumps(diagnostic, indent=2), encoding="utf8"
                        )
                        shot("detail-failure-" + mode)
                        raise AssertionError("Expected exact current Activity control: " + control_text)

                    before = deepcopy(http.calls)
                    submit("Plan my day today")
                    read = review("calendar.list")["action_id"]
                    assert http.calls == before
                    click(".action-controls button.primary")
                    until(lambda: store.task(read)["state"] == "verified", seconds=25)
                    until(lambda: js("studioActionReview?.terminal==='verified'&&!pending"), seconds=20)
                    read_calls = deepcopy(http.calls)
                    assert len(read_calls) == len(before) + 1
                    detail(read, "verified", "Remove this event")
                    until(
                        lambda: js(
                            "[...el('studio-tasks').querySelectorAll('button')].filter(b=>b.textContent==='Remove this event').length===1"
                        ),
                        seconds=25,
                    )
                    view = js("details.filter(v=>v.detail?.calendar_cancel).at(-1).detail.calendar_cancel")
                    assert [e["event_id"] for e in view["events"]] == [f.event_id]
                    js(
                        "[...el('studio-tasks').querySelectorAll('button')].find(b=>b.textContent==='Remove this event').click()"
                    )
                    until(lambda: js("!el('studio-calendar-cancel-panel').hidden"))
                    assert js(
                        "el('studio-calendar-cancel-panel').innerText.includes('Owner-created event')&&document.querySelector('#studio-calendar-cancel-panel .controls button.primary').disabled"
                    )
                    if mode == "verified":
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            deviceScaleFactor=1,
                            mobile=False,
                        )
                        js("el('studio-calendar-cancel-panel').scrollIntoView({block:'center'})")
                        assert js("document.documentElement.scrollWidth<=innerWidth+2")
                        shot("01-mobile-explicit-removal-consent")
                        rpc("Emulation.clearDeviceMetricsOverride")
                    click("#studio-calendar-cancel-panel input[type=checkbox]")
                    click("#studio-calendar-cancel-panel .controls button.primary")
                    r = review("calendar.cancel")
                    a = r["action_id"]
                    assert (
                        r["arguments"]["event_id"] == f.event_id
                        and r["arguments"]["summary"] == "Owner-created event"
                        and r["arguments"]["etag"] == '"v1"'
                    )
                    assert js(
                        "document.querySelector('.action-controls button.primary').textContent==='Approve event removal'"
                    )
                    assert (
                        store.task(a)["state"] == "proposed"
                        and f.transport.effects == 0
                        and http.calls == read_calls
                    )
                    if mode == "verified":
                        shot("02-exact-separate-destructive-review")
                    if mode == "uncertain":
                        f.transport.readback_mode = "missing"
                    click(".action-controls button.primary")
                    until(lambda: store.task(a)["state"] == mode, seconds=25)
                    assert f.transport.effects == 1 and len(f.transport.delete_calls) == 1
                    assert (
                        http.events[("primary", f.event_id)] == {"id": f.event_id, "status": "cancelled"}
                        and http.events[("primary", "neighbor")] == f.neighbor
                    )
                    assert f.transport.delete_calls[0][1]["headers"][
                        "If-Match"
                    ] == '"v1"' and f.transport.delete_calls[0][1]["params"] == {"sendUpdates": "none"}
                    until(
                        lambda: js(f"studioActionReview?.terminal==={json.dumps(mode)}&&!pending"), seconds=20
                    )
                    if mode == "verified":
                        assert store.task(a)["result"]["data"]["provider_accepted"]
                        mark(
                            "exact created event selected, checked destructive consent, separate approval, one conditional DELETE verified independently; neighbor untouched"
                        )
                    else:
                        f.transport.readback_mode = None
                        before_check = len(http.calls)
                        detail(a, "uncertain", "Check cancellation outcome")
                        until(
                            lambda: js(
                                "[...el('studio-tasks').querySelectorAll('button')].some(b=>b.textContent==='Check cancellation outcome')"
                            ),
                            seconds=25,
                        )
                        shot("03-uncertain-read-only-recheck")
                        js(
                            "[...el('studio-tasks').querySelectorAll('button')].find(b=>b.textContent==='Check cancellation outcome').click()"
                        )
                        until(lambda: store.task(a)["state"] == "verified", seconds=25)
                        assert (
                            len(http.calls) == before_check + 1
                            and http.calls[-1][0] == "GET"
                            and len(f.transport.delete_calls) == 1
                        )
                        mark(
                            "accepted deletion with ambiguous 404 remains uncertain; explicit new exact GET-only check verifies cancelled state without retry"
                        )
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
            finally:
                f.doCleanups()
    marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
    assert len(marker) == 1 and marker[0]["verified_closed"] and marker[0]["body_state"] == "completed"
    assert hashes() == frozen
    mark(
        "closed",
        complete=True,
        source_unchanged=True,
        owned_browser_closed=True,
        fixture_deletions_per_case=1,
        model_calls=0,
    )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))

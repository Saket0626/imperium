"""Actual normal owner checklist -> independent reviewed Calendar event fixture."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from test_pilot_studio_local_plan import StudioLocalPlanTests
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    "ops/test_voice_studio_checklist_calendar.py",
    "prototype/tests/test_pilot_studio_checklist_calendar_handoff.py",
    *[
        "prototype/imperium/pilot/" + name
        for name in (
            "studio_calendar_entry.py",
            "studio_local_checklist.py",
            "local_voice.py",
            "local_review.py",
            "engine.py",
            "store.py",
            "google.py",
            "voice_lab/calendar-entry.js",
            "voice_lab/local-checklist-panel.js",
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
        "evidence": "Actual authenticated Chrome normal Studio, real local checklist DB and disposable Google Calendar HTTP fixture; no physical hearing or provider access.",
        "stages": [],
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    h = StudioLocalPlanTests()
    h.setUp()
    try:
        f = h.owner()
        title = 'Prepare café "draft" <literal>'
        h.create_checklist(title, "2026-11-17")
        h.create_checklist("Undated local item", None)
        h.create_checklist("Already completed", "2026-11-17", completed=True)
        h.create_checklist("x" * 201, None)
        f.session.close()
        http = f.base.http
        before = deepcopy(http.calls)
        with (
            patch("requests.Session.send", side_effect=AssertionError("real HTTP")) as network,
            patch.object(f.base.model, "respond", side_effect=AssertionError("model called")) as model,
            room(f.base.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-checklist-calendar-chrome-") as (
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
            until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"), seconds=25)
            if js("!el('studio-onboarding').hidden"):
                click("#setup-skip")
            js("""el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));
            window.wire=[];window.reviews=[];window.replies=[];const oldSend=WebSocket.prototype.send;
            WebSocket.prototype.send=function(data){try{wire.push(JSON.parse(data))}catch{}return oldSend.call(this,data)};
            ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review')reviews.push(v);if(v.type==='reply')replies.push(v)}catch{}});""")
            click('[data-workspace-destination="activity"]')
            until(
                lambda: js(
                    "!el('studio-local-checklist').hidden&&!el('studio-local-checklist-open').disabled&&!el('studio-calendar-entry-open').disabled"
                ),
                seconds=15,
            )

            def open_checklist():
                if js("el('studio-local-checklist-body').hidden"):
                    click("#studio-local-checklist-open")
                until(
                    lambda: js(
                        "!!el('studio-local-checklist-list')&&el('studio-local-checklist-list').textContent.includes('Already completed')"
                    ),
                    seconds=15,
                )

            def row_button(name):
                return f"[...([...el('studio-local-checklist-list').querySelectorAll('li')].find(n=>n.querySelector('strong')?.textContent==={json.dumps(name)})?.querySelectorAll('button')??[])].find(b=>b.textContent==='Prepare Calendar event')"

            def choose(name):
                expr = row_button(name)
                assert js("!!(" + expr + ")"), name
                js("(" + expr + ").click()")

            def ready_form():
                until(
                    lambda: js(
                        "!el('studio-calendar-entry-panel').hidden&&!!el('studio-calendar-entry-panel').querySelector('textarea')"
                    ),
                    seconds=15,
                )
                return js(
                    "(()=>{const p=el('studio-calendar-entry-panel'),a=p.querySelectorAll('input');return {title:p.querySelector('textarea').value,start_date:a[0].value,start_clock:a[1].value,end_date:a[2].value,end_clock:a[3].value}})()"
                )

            def button(label):
                js(
                    f"[...el('studio-calendar-entry-panel').querySelectorAll('button')].find(b=>b.textContent==={json.dumps(label)}).click()"
                )

            def count():
                with f.store.read_db() as db:
                    return db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0]

            open_checklist()
            assert not js("!!(" + row_button("Already completed") + ")") and not js(
                "!!(" + row_button("x" * 201) + ")"
            )
            # Stale source revision while the browser still has the old list.
            with f.store.db() as db:
                changed = title + " revised"
                db.execute(
                    "UPDATE studio_local_checklist SET title=?,revision=revision+1,updated=? WHERE account_id=? AND title=?",
                    (changed, f.clock_owner.now, "owner", title),
                )
            choose(title)
            until(
                lambda: js("el('studio-local-checklist-status').textContent.includes('changed')"), seconds=15
            )
            assert js("el('studio-calendar-entry-panel').hidden") and count() == 0 and http.calls == before
            mark("host rejects changed displayed checklist source before opening")
            open_checklist()
            choose("Undated local item")
            assert ready_form() == {
                "title": "Undated local item",
                "start_date": "",
                "start_clock": "",
                "end_date": "",
                "end_clock": "",
            }
            assert count() == 0 and http.calls == before
            button("Cancel")
            open_checklist()
            js("el('text').value='Preserve unsent chat';el('text').dispatchEvent(new Event('input'))")
            choose(changed)
            assert ready_form() == {
                "title": changed,
                "start_date": "2026-11-17",
                "start_clock": "",
                "end_date": "2026-11-17",
                "end_clock": "",
            }
            assert js("el('text').value==='Preserve unsent chat'") and count() == 0 and http.calls == before
            assert js(
                "wire.filter(v=>v.type==='studio-local-checklist-calendar-draft').every(v=>Object.keys(v).sort().join(',')==='digest,generation,id,request,scope,type')"
            )
            assert js("wire.filter(v=>v.type==='studio-calendar-entry-check'||v.type==='text').length===0")
            shot("01-selected-source-blank-clock")
            mark("verified selected literal and optional date copied; both time fields blank, no effect")
            final_title = changed + " (edited)"
            js(
                f"""(()=>{{const p=el('studio-calendar-entry-panel'),a=p.querySelectorAll('input');p.querySelector('textarea').value={json.dumps(final_title)};a[0].value='2026-11-18';a[1].value='13:15';a[2].value='2026-11-18';a[3].value='14:00';[p.querySelector('textarea'),...a].forEach(n=>n.dispatchEvent(new Event('input')));}})()"""
            )
            button("Check times")
            until(
                lambda: js("el('studio-calendar-entry-panel').innerText.includes('Exact event for review')"),
                seconds=15,
            )
            assert js("el('studio-calendar-entry-panel').innerText.includes('UTC-06:00')")
            button("Request exact review")
            until(
                lambda: js("el('studio-calendar-entry-panel').innerText.includes('unsent chat draft')"),
                seconds=10,
            )
            assert js("el('text').value==='Preserve unsent chat'") and count() == 0 and http.calls == before
            js("el('text').value='';el('text').dispatchEvent(new Event('input'))")
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("el('studio-calendar-entry-panel').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("02-mobile-exact-times-preview")
            rpc("Emulation.clearDeviceMetricsOverride")
            button("Request exact review")
            until(
                lambda: js(
                    "reviews.some(x=>x.review?.operation==='calendar.create')&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                ),
                seconds=20,
            )
            review = js("reviews.filter(x=>x.review?.operation==='calendar.create').at(-1).review")
            expected = {
                "summary": final_title,
                "start": "2026-11-18T13:15:00-06:00",
                "end": "2026-11-18T14:00:00-06:00",
                "timezone": "America/Chicago",
                "calendar_id": "primary",
                "attendees": [],
                "send_updates": "none",
            }
            assert (
                review["arguments"] == expected
                and f.store.task(review["action_id"])["state"] == "proposed"
                and http.calls == before
            )
            assert js("replies.at(-1).timing.model_ms===0")
            local_before = h.snapshot()["checklist"]
            shot("03-separate-exact-calendar-review")
            click(".action-controls button.primary")
            until(lambda: f.store.task(review["action_id"])["state"] == "verified", seconds=25)
            until(
                lambda: js(
                    "document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"
                ),
                seconds=20,
            )
            assert (
                http.create_count == 1 and len(http.events) == 1 and h.snapshot()["checklist"] == local_before
            )
            [(calendar, event_id)] = http.events
            remote = http.events[(calendar, event_id)]
            assert calendar == "primary" and remote["summary"] == final_title and remote["attendees"] == []
            assert remote["start"] == {"dateTime": expected["start"], "timeZone": expected["timezone"]}
            assert remote["end"] == {"dateTime": expected["end"], "timeZone": expected["timezone"]}
            writes = [x for x in http.calls if x[0] == "POST"]
            assert len(writes) == 1 and writes[0][2]["params"] == {"sendUpdates": "none"}
            assert any(x[0] == "GET" and x[1].endswith("/" + event_id) for x in http.calls)
            assert not f.base.pilot.run_once() and not model.called and not network.called
            shot("04-verified-one-calendar-event")
            mark(
                "one separately approved edited Calendar event independently verified; original checklist unchanged",
                fixture_calendar_writes=1,
                model_calls=0,
                checklist_unchanged=True,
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
        h.doCleanups()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

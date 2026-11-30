"""Actual normal/Offline Studio checklist → separate reviewed local reminder."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from test_pilot_studio_local_plan import StudioLocalPlanTests
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "ops/test_voice_studio_checklist_reminder.py",
    "ops/test_studio_local_checklist_ui.mjs",
    "ops/test_studio_reminder_entry_ui.mjs",
    "ops/studio_fixture_process.py",
    "ops/test_voice_studio_workflow.py",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/studio_local_checklist.py",
    "prototype/imperium/pilot/studio_reminder_entry.py",
    "prototype/imperium/pilot/studio_reminders.py",
    "prototype/imperium/pilot/voice_lab/index.html",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "prototype/imperium/pilot/voice_lab/studio.js",
    "prototype/imperium/pilot/voice_lab/studio.css",
    "prototype/imperium/pilot/voice_lab/local-checklist-panel.js",
    "prototype/imperium/pilot/voice_lab/reminder-entry-panel.js",
)
DATED = 'Prepare café "draft" <img src=x> — bring notebook'
UNDATED = "Read the next chapter"
DONE = "Already checked off"
DAY = "2026-11-17"
CLOCK = "13:45"
AT = DAY + "T" + CLOCK + ":00-06:00"
ZONE = "America/Chicago"
COMMAND = f"Create local reminder at {AT} in {ZONE} with exact text " + json.dumps(DATED, ensure_ascii=False)


def hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    pinned = hashes()
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "stages": [],
        "source_sha256": pinned,
        "evidence": "actual authenticated Chrome, disposable normal/Offline owners, real durable local reminder executor",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    helpers = []
    try:
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
        ) as outbound:
            for offline in (False, True):
                helper = StudioLocalPlanTests()
                helper.setUp()
                helpers.append(helper)
                f = helper.owner(offline=offline)
                helper.create_checklist(DATED, DAY)
                helper.create_checklist(UNDATED, None)
                helper.create_checklist(DONE, DAY, completed=True)
                f.session.close()
            with browser(chrome, output, profile_prefix="vance-checklist-reminder-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ):
                clock_script = None
                for offline, helper in zip((False, True), helpers, strict=True):
                    f = helper.f
                    flavor = "offline" if offline else "normal"
                    baseline = helper.snapshot()
                    model_count = len(helper.fixture.calls(f))
                    with room(f.base.pilot) as lab:
                        if clock_script is not None:
                            rpc("Page.removeScriptToEvaluateOnNewDocument", identifier=clock_script)
                        clock_script = rpc(
                            "Page.addScriptToEvaluateOnNewDocument",
                            source=f"Date.now=()=>{int(f.clock_owner.now * 1000)};",
                        )["identifier"]
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            ),
                            seconds=25,
                        )
                        if js("!el('studio-onboarding').hidden"):
                            click("#setup-skip")
                        js("""el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));
                         window.checklistRequests=[];window.timeRequests=[];window.turnRequests=[];window.reviewFrames=[];window.replyTimings=[];
                         ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type==='local-review')reviewFrames.push(v);if(v.type==='reply'&&v.timing)replyTimings.push(v.timing);}catch{}});
                         const original=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type?.startsWith('studio-local-checklist-'))checklistRequests.push(v);if(v.type==='studio-reminder-time-check')timeRequests.push(v);if(v.type==='text')turnRequests.push(v);}catch{}return original.call(this,raw);};true""")
                        click('[data-workspace-destination="activity"]')
                        until(
                            lambda: js(
                                "!el('studio-local-checklist').hidden&&!el('studio-local-checklist-open').disabled&&!el('studio-reminder-new').disabled"
                            ),
                            seconds=20,
                        )

                        def open_checklist():
                            if js("el('studio-local-checklist-body').hidden"):
                                click("#studio-local-checklist-open")
                            until(
                                lambda: js(
                                    "!!el('studio-local-checklist-list')&&el('studio-local-checklist-list').textContent.includes('Already checked off')"
                                ),
                                seconds=15,
                            )

                        def choose(title, *, preserve_button=False):
                            return js(
                                f"""(()=>{{const row=[...el('studio-local-checklist-list').querySelectorAll('li')].find(n=>n.querySelector('strong')?.textContent==={json.dumps(title)});const button=[...(row?.querySelectorAll('button')??[])].find(b=>b.textContent==='Prepare local reminder');if(button){{if({str(preserve_button).lower()})window.detachedReminderButton=button;button.click();}}return !!button;}})()"""
                            )

                        def control(label):
                            js(
                                f"Array.from(el('studio-reminder-entry-panel').querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)}).click()"
                            )

                        def form():
                            until(
                                lambda: js(
                                    "!el('studio-reminder-entry-panel').hidden&&!!el('studio-reminder-entry-panel').querySelector('textarea')"
                                ),
                                seconds=10,
                            )
                            return js(
                                """(()=>{const p=el('studio-reminder-entry-panel');return [p.querySelector('input[type=date]').value,p.querySelector('input[type=time]').value,p.querySelector('textarea').value];})()"""
                            )

                        def set_field(selector, value):
                            js(
                                f"(()=>{{const n=el('studio-reminder-entry-panel').querySelector({json.dumps(selector)});n.value={json.dumps(value)};n.dispatchEvent(new Event('input',{{bubbles:true}}));return true;}})()"
                            )

                        def composer(value):
                            js(
                                f"el('text').value={json.dumps(value)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                            )

                        open_checklist()
                        assert not choose(DONE)
                        assert choose(DATED, preserve_button=True)
                        assert form() == [DAY, "", DATED]
                        assert js(
                            "el('studio-local-checklist-body').hidden&&el('studio-reminder-entry-panel').textContent.includes('Nothing scheduled')"
                        )
                        js("detachedReminderButton.click();true")
                        control("Check time")
                        assert form() == [DAY, "", DATED]
                        assert js("!timeRequests.length&&!turnRequests.length&&!reviewFrames.length")
                        assert helper.snapshot() == baseline
                        # A distinct checklist selection must not destroy an existing draft.
                        open_checklist()
                        assert choose(UNDATED)
                        assert form() == [DAY, "", DATED]
                        assert js(
                            "el('studio-local-checklist-status').textContent.includes('Could not open')"
                        )
                        control("Cancel")
                        assert choose(UNDATED)
                        assert form() == ["", "", UNDATED]
                        control("Cancel")
                        assert js(
                            "el('studio-reminder-entry-panel').hidden&&!turnRequests.length&&!timeRequests.length"
                        )
                        assert helper.snapshot() == baseline
                        mark(flavor + "-dated-undated-cancel-stale-row-and-no-draft-replacement")

                        open_checklist()
                        assert choose(DATED)
                        assert form() == [DAY, "", DATED]
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            deviceScaleFactor=1,
                            mobile=False,
                        )
                        js("el('studio-reminder-entry-panel').scrollIntoView({block:'center'});true")
                        assert js(
                            "document.documentElement.scrollWidth<=innerWidth&&el('studio-reminder-entry-panel').scrollWidth<=el('studio-reminder-entry-panel').clientWidth+1"
                        )
                        screenshot(flavor + "-checklist-reminder-draft-mobile")
                        set_field("input[type=time]", CLOCK)
                        control("Check time")
                        until(
                            lambda: js(
                                "el('studio-reminder-entry-panel').textContent.includes('Exact UTC: 2026-11-17T19:45:00+00:00')"
                            ),
                            seconds=12,
                        )
                        assert js(
                            "timeRequests.length===1&&Object.keys(timeRequests[0]).sort().join(',')==='choice,clock,date,generation,request,scope,type'"
                        )
                        assert helper.snapshot() == baseline and not js("turnRequests.length")
                        composer("Keep this unrelated unsent draft")
                        control("Request exact review")
                        assert js(
                            "el('text').value==='Keep this unrelated unsent draft'&&!turnRequests.length&&el('studio-reminder-entry-panel').textContent.includes('not submitted')"
                        )
                        composer("")
                        control("Request exact review")
                        until(
                            lambda: js(
                                "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled&&reviewFrames.length===1"
                            ),
                            seconds=20,
                        )
                        frame = js("reviewFrames[0].review")
                        action = frame["action_id"]
                        assert frame["arguments"] == {"at": AT, "text": DATED}
                        task = f.store.task(action)
                        assert task["state"] == "proposed" and task["args"]["arguments"] == frame["arguments"]
                        before_confirm = helper.snapshot()
                        assert before_confirm["checklist"] == baseline["checklist"]
                        assert before_confirm["studio_reminders"] == baseline["studio_reminders"]
                        assert js(
                            f"turnRequests.length===1&&turnRequests[0].text==={json.dumps(COMMAND)}&&replyTimings.at(-1).planning_path==='exact-owner-local-reminder-form'&&replyTimings.at(-1).model_ms===0"
                        )
                        screenshot(flavor + "-checklist-reminder-exact-review-mobile")
                        click(".action-controls button.primary")
                        until(
                            lambda: js(
                                "document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"
                            ),
                            seconds=20,
                        )
                        after = helper.snapshot()
                        assert after["checklist"] == baseline["checklist"]
                        for table in (
                            "studio_reminder_series",
                            "studio_reminder_series_occurrences",
                            "studio_reminder_series_events",
                            "studio_reminder_snoozes",
                            "schedules",
                            "memories",
                            "usage",
                        ):
                            assert after[table] == baseline[table], table
                        assert len(after["studio_reminders"]) == len(baseline["studio_reminders"]) + 1
                        with f.store.read_db() as db:
                            saved = dict(
                                db.execute(
                                    "SELECT * FROM studio_reminders WHERE action_id=?", (action,)
                                ).fetchone()
                            )
                            assert (
                                saved["state"] == "scheduled"
                                and saved["due_at"] == datetime.fromisoformat(AT).timestamp()
                            )
                        task = f.store.task(action)
                        assert (
                            task["state"] == "verified"
                            and task["result"]["notification"] == "local-visual-only"
                        )
                        assert len(helper.fixture.calls(f)) == model_count
                        assert js(
                            "!document.querySelector('.action-controls button.primary')&&document.querySelector('.action-result p')?.textContent.includes('No text or call is scheduled.')"
                        )
                        mark(flavor + "-one-exact-separate-reviewed-schedule-no-checklist-change")
                        click("#leave")
                        until(
                            lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=12
                        )
            assert not outbound.call_count
    finally:
        for helper in helpers:
            helper.doCleanups()
    markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
    assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
    assert hashes() == pinned
    mark(
        "closed",
        complete=True,
        source_unchanged=True,
        owned_browser_closed=True,
        reviewed_local_schedules=2,
        model_calls=0,
        mobile_no_overflow=True,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

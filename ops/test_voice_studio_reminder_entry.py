"""Actual Chromium exact reminder form; disposable clock, no model or carrier."""

import argparse
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from imperium.pilot import studio_reminders
from imperium.pilot.store import Store, encode
from imperium.pilot.studio_owner import build_owner_pilot
from test_voice_studio_lead_queue import Model
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def epoch(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual authenticated Chromium, disposable owner local reminder journal and clock",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-reminder-entry-fixture-") as folder:
        now = [epoch("2026-11-01T06:29:00Z")]
        store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: now[0])
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        model = Model()
        pilot = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", daily_model_calls=20, allow_local_only=True
        )
        studio_reminders.initialize(store)
        text = 'Synthetic <img src=x> "literal"\nPath C:\\notes — ñ.'
        at = "2026-11-01T01:30:00-06:00"
        expected_command = f"Create local reminder at {at} in America/Chicago with exact text " + json.dumps(
            text, ensure_ascii=False
        )

        def counts():
            with store.read_db() as db:
                return tuple(
                    db.execute(sql).fetchone()[0]
                    for sql in (
                        "SELECT COUNT(*) FROM studio_reminders",
                        "SELECT COUNT(*) FROM tasks WHERE kind='action'",
                        "SELECT COUNT(*) FROM tasks WHERE kind='sms'",
                        "SELECT COUNT(*) FROM schedules",
                    )
                )

        def saved(action):
            with store.read_db() as db:
                row = db.execute("SELECT * FROM studio_reminders WHERE action_id=?", (action,)).fetchone()
                return dict(row) if row else None

        def preference(**updates):
            old = store.account("owner")["preferences"]
            with store.db() as db:
                db.execute("UPDATE accounts SET preferences=? WHERE id='owner'", (encode(old | updates),))

        try:
            assert pilot.connector is None and pilot.sms_adapter is None and pilot.local_reminders_enabled
            baseline = counts()
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
                ) as outbound,
                browser(chrome, output, profile_prefix="vance-reminder-entry-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                clock_script = None

                def enter(lab):
                    nonlocal clock_script
                    # Browser review expiry compares Date.now with the host
                    # timestamp. Both clocks must use the same disposable DST
                    # instant, without bypassing the production expiry check.
                    if clock_script is not None:
                        rpc("Page.removeScriptToEvaluateOnNewDocument", identifier=clock_script)
                    clock_script = rpc(
                        "Page.addScriptToEvaluateOnNewDocument", source=f"Date.now=()=>{int(now[0] * 1000)};"
                    )["identifier"]
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=25,
                    )
                    if js("!document.getElementById('studio-onboarding').hidden"):
                        click("#setup-skip")
                    assert js("Date.now()") == int(now[0] * 1000)
                    js("""document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));
                      window.timeRequests=[];window.timeResponses=[];window.turnRequests=[];window.replyTimings=[];window.reviewFrames=[];
                      ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type==='studio-reminder-time-check')timeResponses.push(v);if(v.type==='reply'&&v.timing)replyTimings.push(v.timing);if(v.type==='local-review')reviewFrames.push(v);}catch{}});
                      const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type==='studio-reminder-time-check')timeRequests.push(v);if(v.type==='text')turnRequests.push(v);}catch{}return original.call(this,data);};""")
                    until(
                        lambda: js(
                            "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                        ),
                        seconds=25,
                    )

                def new():
                    click('[data-workspace-destination="activity"]')
                    until(
                        lambda: js(
                            "!document.getElementById('studio-reminders-panel').hidden&&!document.getElementById('studio-reminder-new').disabled"
                        ),
                        seconds=20,
                    )
                    click("#studio-reminder-new")
                    until(
                        lambda: js(
                            "!document.getElementById('studio-reminder-entry-panel').hidden&&!!document.querySelector('#studio-reminder-entry-panel input[type=date]')"
                        )
                    )
                    assert js(
                        "document.getElementById('studio-reminder-entry-panel').textContent.includes('Saved time zone: America/Chicago')"
                    )

                def fill(date, clock, literal):
                    js(f"""(()=>{{const panel=document.getElementById('studio-reminder-entry-panel');
                      for(const [selector,value] of [['input[type=date]',{json.dumps(date)}],['input[type=time]',{json.dumps(clock)}],['textarea',{json.dumps(literal)}]]){{const control=panel.querySelector(selector);control.value=value;control.dispatchEvent(new Event('input',{{bubbles:true}}));}}}})()""")
                    click("#studio-reminder-entry-panel .controls button.primary")

                def control(label):
                    js(
                        f"Array.from(document.querySelectorAll('#studio-reminder-entry-panel button')).find(b=>b.textContent==={json.dumps(label)}).click()"
                    )

                def leave():
                    if js("document.getElementById('studio-header-state').textContent!=='Session ended'"):
                        click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        )
                    )

                def verify_proposal(command, exact_at, literal, before):
                    try:
                        until(
                            lambda: js(
                                "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                            ),
                            seconds=20,
                        )
                    except TimeoutError:
                        with store.read_db() as db:
                            journal = [
                                dict(row)
                                for row in db.execute(
                                    "SELECT id,kind,state,args,result,error FROM tasks ORDER BY created"
                                )
                            ]
                            messages = [
                                dict(row)
                                for row in db.execute(
                                    "SELECT role,content,intake_timezone FROM messages ORDER BY id"
                                )
                            ]
                        diagnostic = {
                            "browser": js(
                                "({status:document.getElementById('status')?.textContent,header:document.getElementById('studio-header-state')?.textContent,thread:document.getElementById('thread')?.textContent,review:document.getElementById('studio-action-region')?.textContent,entry:document.getElementById('studio-reminder-entry-panel')?.textContent,turnRequests,replyTimings,reviewFrames,sendDisabled:document.getElementById('send')?.disabled})"
                            ),
                            "tasks": journal,
                            "messages": messages,
                            "model_calls": len(model.calls),
                        }
                        (output / "proposal-failure.json").write_text(
                            json.dumps(diagnostic, ensure_ascii=False, indent=2), encoding="utf8"
                        )
                        screenshot("proposal-failure")
                        raise
                    frame = js("reviewFrames.at(-1).review")
                    action = frame["action_id"]
                    assert frame["arguments"] == {"at": exact_at, "text": literal}
                    task = store.task(action)
                    assert task["state"] == "proposed" and task["args"]["arguments"] == frame["arguments"]
                    assert counts() == (before[0], before[1] + 1, *before[2:]) and saved(action) is None
                    assert js(f"turnRequests.at(-1).text==={json.dumps(command)}")
                    assert js(
                        "replyTimings.at(-1).planning_path==='exact-owner-local-reminder-form'&&replyTimings.at(-1).model_ms===0"
                    )
                    with store.read_db() as db:
                        event = task["args"]["local_review"]["event_id"]
                        assert (
                            db.execute(
                                "SELECT content FROM messages WHERE event_id=? AND role='user'", (event,)
                            ).fetchone()[0]
                            == command
                        )
                    return action

                def approve(action, due):
                    click(".action-controls button.primary")
                    until(
                        lambda: js(
                            "document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"
                        ),
                        seconds=20,
                    )
                    assert saved(action)["state"] == "scheduled" and saved(action)["due_at"] == due
                    task = store.task(action)
                    assert (
                        task["state"] == "verified"
                        and task["result"]["verified"] is True
                        and task["result"]["notification"] == "local-visual-only"
                    )
                    assert js(
                        "document.querySelector('.action-result p')?.textContent.includes('No text or call is scheduled.')"
                    )

                with room(pilot) as lab:
                    enter(lab)
                    new()
                    assert counts() == baseline and not js("turnRequests.length")
                    fill("2027-03-14", "02:30", text)
                    until(
                        lambda: js(
                            "document.getElementById('studio-reminder-entry-panel').textContent.includes('does not exist')"
                        )
                    )
                    assert js(
                        "!Array.from(document.querySelectorAll('#studio-reminder-entry-panel button')).some(x=>x.textContent==='Request exact review')"
                    )
                    assert counts() == baseline and not js("turnRequests.length")
                    fill("2026-11-01", "01:30", text)
                    until(
                        lambda: js(
                            "document.getElementById('studio-reminder-entry-panel').textContent.includes('occurs twice')"
                        )
                    )
                    assert js(
                        "Array.from(document.querySelectorAll('.reminder-entry-choices button')).every(x=>!x.disabled)&&document.querySelectorAll('.reminder-entry-choices button').length===2"
                    )
                    screenshot("reminder-fold-options-desktop")
                    control("Second occurrence · UTC-06:00 · 07:30 UTC")
                    until(
                        lambda: js(
                            "document.getElementById('studio-reminder-entry-panel').textContent.includes('Exact UTC: 2026-11-01T07:30:00+00:00')"
                        )
                    )
                    assert js(
                        f"document.querySelector('.reminder-entry-text').textContent==={json.dumps(text)}&&!document.querySelector('#studio-reminder-entry-panel img, #studio-reminder-entry-panel script')"
                    )
                    assert js(
                        "timeRequests.every(v=>Object.keys(v).sort().join(',')==='choice,clock,date,generation,request,scope,type')&&timeRequests.at(-1).choice==='second'"
                    )
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js(
                        "document.getElementById('studio-reminder-entry-panel').scrollIntoView({block:'center'})"
                    )
                    assert js(
                        "document.documentElement.scrollWidth<=innerWidth&&document.getElementById('studio-reminder-entry-panel').scrollWidth<=document.getElementById('studio-reminder-entry-panel').clientWidth+1"
                    )
                    screenshot("reminder-exact-time-mobile")
                    js(
                        "document.getElementById('text').value='Existing unsent draft';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                    )
                    control("Request exact review")
                    assert js(
                        "document.getElementById('text').value==='Existing unsent draft'&&!turnRequests.length&&document.getElementById('studio-reminder-entry-panel').textContent.includes('not submitted')"
                    )
                    assert counts() == baseline
                    js(
                        "document.getElementById('text').value='';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                    )
                    mark(
                        "nonexistent-and-explicit-fold-time-check-no-task",
                        mobile_no_overflow=True,
                        unsent_draft_preserved=True,
                    )

                    control("Request exact review")
                    action = verify_proposal(expected_command, at, text, baseline)
                    assert js(
                        "document.getElementById('studio-reminder-entry-panel').hidden&&document.getElementById('studio-reminder-new').getAttribute('aria-expanded')==='false'"
                    )
                    rpc("Emulation.clearDeviceMetricsOverride")
                    screenshot("reminder-standard-review-before-approval")
                    approve(action, epoch("2026-11-01T07:30:00Z"))
                    mark(
                        "actual-owner-turn-standard-approval-and-verified-local-receipt",
                        exact_fold_offset="-06:00",
                        model_calls=0,
                    )
                    leave()

                preference(quiet_start="00:00", quiet_end="00:00")
                now[0] = epoch("2026-11-01T07:30:01Z")
                with room(pilot) as lab:
                    enter(lab)
                    until(
                        lambda: js(
                            "!document.getElementById('studio-reminders-panel').hidden&&!document.getElementById('studio-reminder-manage').disabled"
                        ),
                        seconds=15,
                    )
                    click("#studio-reminder-manage")
                    until(
                        lambda: js(
                            f"document.getElementById('studio-reminder-saved').textContent.includes({json.dumps(text)})"
                        ),
                        seconds=15,
                    )
                    # Quiet policy deliberately holds the original schedule;
                    # a due transition occurs only when contact becomes allowed.
                    assert saved(action)["state"] == "scheduled" and js(
                        "document.getElementById('studio-reminder-due').children.length===0"
                    )
                    preference(quiet_start=None, quiet_end=None)
                    until(
                        lambda: js(
                            f"document.getElementById('studio-reminder-due').textContent.includes({json.dumps(text)})"
                        ),
                        seconds=15,
                    )
                    assert saved(action)["state"] == "due"
                    js(
                        "Array.from(document.querySelectorAll('#studio-reminder-due button')).find(b=>b.textContent==='Mark read').click()"
                    )
                    until(lambda: saved(action)["state"] == "acknowledged")
                    mark("quiet-hours-hold-and-existing-local-notice-acknowledgment")

                    new()
                    pending = "Synthetic unsent private entry"
                    fill("2026-11-02", "09:00", pending)
                    until(
                        lambda: js(
                            "Array.from(document.querySelectorAll('#studio-reminder-entry-panel button')).some(b=>b.textContent==='Request exact review')"
                        )
                    )
                    old = js("timeResponses.at(-1)")
                    js(
                        "document.getElementById('text').value='Company on habitat';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                    )
                    click("#send")
                    until(
                        lambda: js(
                            "document.getElementById('studio-reminder-entry-panel').hidden&&document.getElementById('studio-reminders-panel').hidden"
                        )
                    )
                    js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                    assert js(
                        f"!document.body.textContent.includes({json.dumps(pending)})&&document.getElementById('studio-reminder-entry-panel').hidden"
                    )
                    with store.read_db() as db:
                        assert pending not in "\n".join(db.iterdump())
                    leave()
                    mark("private-turn-and-late-time-frame-retirement")

                offline_model = Model()
                offline = build_owner_pilot(
                    {"state_directory": folder},
                    store,
                    offline_model,
                    "owner",
                    daily_model_calls=20,
                    allow_local_only=True,
                    offline=True,
                )
                try:
                    with room(offline) as lab:
                        enter(lab)
                        js(
                            "document.getElementById('text').value='Company off';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                        )
                        click("#send")
                        until(
                            lambda: js(
                                "!document.getElementById('studio-reminders-panel').hidden&&!document.getElementById('studio-reminder-new').disabled"
                            ),
                            seconds=20,
                        )
                        new()
                        offline_text = "Offline exact synthetic reminder"
                        offline_at = "2026-11-02T09:00:00-06:00"
                        before = counts()
                        fill("2026-11-02", "09:00", offline_text)
                        until(
                            lambda: js(
                                "Array.from(document.querySelectorAll('#studio-reminder-entry-panel button')).some(b=>b.textContent==='Request exact review')"
                            )
                        )
                        control("Request exact review")
                        second = verify_proposal(
                            f'Create local reminder at {offline_at} in America/Chicago with exact text "{offline_text}"',
                            offline_at,
                            offline_text,
                            before,
                        )
                        approve(second, epoch("2026-11-02T15:00:00Z"))
                        assert (
                            not offline_model.calls
                            and offline.connector is None
                            and offline.sms_adapter is None
                        )
                        leave()
                        mark("offline-owner-form-and-verified-local-only-receipt")
                finally:
                    offline.close()
                assert not outbound.call_count and not model.calls
            assert counts() == (baseline[0] + 2, baseline[1] + 2, *baseline[2:])
            markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
            assert (
                len(markers) == 1
                and markers[0]["verified_closed"] is True
                and markers[0]["body_state"] == "completed"
            )
            if markers[0]["mechanism"] == "windows-child-job":
                assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
            mark(
                "closed",
                complete=True,
                verified_local_schedules=2,
                provider_calls=0,
                carrier_tasks=0,
                owner_browser_closed=True,
            )
        finally:
            pilot.close()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

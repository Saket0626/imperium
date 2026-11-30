"""Actual authenticated Chrome records one saved verified lead stage, no new provider effect."""

import argparse
import json
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
from test_pilot_studio_lead_outcome import LeadOutcomeTests
from test_voice_studio_reminders import room
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until

ROOT = Path(__file__).resolve().parents[1]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    files = [
        ROOT / "prototype/imperium/pilot" / p
        for p in (
            "studio_lead_outcome.py",
            "studio_lead_send.py",
            "studio_lead_queue.py",
            "store.py",
            "google.py",
            "local_voice.py",
            "voice_lab/lead-outcome-panel.js",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
            "voice_lab/index.html",
        )
    ]
    pins = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}
    report = {"complete": False, "spend": 0, "real_provider_calls": 0, "source_sha256": pins, "stages": []}

    def mark(stage, **data):
        report["stages"].append(stage)
        report.update(data)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = LeadOutcomeTests()
    f.setUp()
    f.session.close()
    try:
        f.f.f.now += 701
        base = f.row()
        links = f.links()
        with (
            patch("requests.Session.send", side_effect=AssertionError("no real network")),
            patch.object(f.f.f.model, "respond", side_effect=AssertionError("no model")),
        ):
            with browser(chrome, output, profile_prefix="vance-lead-outcome-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=f"Date.now=()=>{int(f.f.f.now * 1000)};")
                with room(f.pilot) as lab:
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
                    window.outcomes=[];window.queueFrames=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type.startsWith('studio-lead-outcome-'))outcomes.push(v);if(v.type==='studio-lead-queue')queueFrames.push(v);}catch{}});
                    window.outcomeRequests=[];const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type.startsWith('studio-lead-outcome-'))outcomeRequests.push(v)}catch{}return original.call(this,data);};""")
                    until(
                        lambda: js("document.body.dataset.stage==='room'&&!el('send').disabled"), seconds=20
                    )
                    click('[data-workspace-destination="activity"]')
                    click("#studio-lead-queue-open")
                    until(lambda: js("!!document.querySelector('.lead-outcome-open')"), seconds=15)
                    assert js(
                        f"!el('studio-lead-queue-content').textContent.includes({json.dumps(f.f.payload['to'])})&&outcomeRequests.length===0"
                    )

                    def preview():
                        click(".lead-outcome-open")
                        until(
                            lambda: js(
                                "document.querySelector('.lead-outcome-form button.primary')?.textContent==='Record verified follow-up'"
                            ),
                            seconds=15,
                        )
                        assert js(
                            f"document.querySelector('.lead-outcome-form').textContent.includes({json.dumps(f.f.payload['to'])})&&document.querySelector('.lead-outcome-form').textContent.includes('delivery to the recipient is unknown')"
                        )
                        assert js(
                            f"!document.querySelector('.lead-outcome-form').textContent.includes({json.dumps(f.f.payload['body'])})"
                        )
                        assert f.row() == base
                        return js("outcomes.filter(v=>v.type==='studio-lead-outcome-preview').at(-1)")

                    old = preview()
                    shot("lead-outcome-preview-desktop")
                    js(
                        "[...document.querySelectorAll('.lead-outcome-form button')].find(b=>b.textContent==='Keep current stage').click()"
                    )
                    assert f.row() == base
                    js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                    assert js("!document.querySelector('.lead-outcome-form')")
                    mark("exact_preview_cancel_and_stale_frame")
                    old = preview()
                    with f.store.db() as db:
                        db.execute("UPDATE lead_workflows SET revision=revision+1 WHERE account_id='owner'")
                    until(lambda: js("!document.querySelector('.lead-outcome-form')"), seconds=15)
                    assert f.row() == base
                    with f.store.db() as db:
                        db.execute("UPDATE lead_workflows SET revision=revision-1 WHERE account_id='owner'")
                    js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                    assert js("!document.querySelector('.lead-outcome-form')")
                    mark("current_workflow_drift_retired")
                    click("#studio-lead-queue-refresh")
                    until(lambda: js("!!document.querySelector('.lead-outcome-open')"), seconds=15)
                    preview()
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("document.querySelector('.lead-outcome-form').scrollIntoView({block:'center'})")
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    shot("lead-outcome-preview-mobile")
                    click(".lead-outcome-form button.primary")
                    until(lambda: f.row()["stage"] == "followup_verified", seconds=15)
                    until(
                        lambda: js(
                            "el('studio-lead-queue-content').textContent.includes('Follow-up verified in saved stage')&&!document.querySelector('.lead-outcome-open')"
                        ),
                        seconds=15,
                    )
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    shot("lead-outcome-recorded-mobile")
                    assert f.links() == links
                    assert f.row() == base | {"stage": "followup_verified", "updated": f.f.f.now}
                    assert f.store.task(f.action) == f.original
                    assert f.f.f.http.calls == f.calls
                    assert js("outcomeRequests.filter(v=>v.type==='studio-lead-outcome-confirm').length===1")
                    with f.store.read_db() as db:
                        assert (
                            db.execute(
                                "SELECT count(*) FROM activity WHERE task_id=? AND event='studio-lead-followup-recorded'",
                                (f.action,),
                            ).fetchone()[0]
                            == 1
                        )
                    mark(
                        "one_confirmed_local_stage_original_receipt_unchanged",
                        mobile_no_overflow=True,
                        fixture_send_count_before_after=[1, 1],
                    )
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=15)
        f.assert_no_external()
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert (
            len(markers) == 1
            and markers[0]["verified_closed"] is True
            and markers[0]["body_state"] == "completed"
        ), markers
        if markers[0]["mechanism"] == "windows-child-job":
            assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
        assert pins == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}
        mark("closed", complete=True)
        return report
    finally:
        f.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))

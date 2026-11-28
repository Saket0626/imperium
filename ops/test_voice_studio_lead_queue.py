"""Authenticated actual Chromium read-only lead journal fixture."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot.contracts import Evidence
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.store import Store, utc
from imperium.pilot.studio_owner import build_owner_pilot
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


class Model:
    def __init__(self):
        self.calls = []

    def respond(self, **context):
        self.calls.append(context)
        raise AssertionError("lead inspector must not call model")


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    evidence = {"complete": False, "provider_calls": 0, "spend": 0, "stages": []}

    def mark(stage, **details):
        evidence["stages"].append(stage)
        evidence.update(details)
        (output / "report.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf8"
        )

    with TemporaryDirectory(prefix="vance-lead-queue-fixture-") as folder:
        now = time.time()
        store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: now)
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        config = {
            "workflow_id": "fixture-leads",
            "allowed_sources": ["owner", "gmail"],
            "allowed_recipients": ["fixture@example.test"],
            "required_fields": ["email", "need"],
        }
        workflow = LeadWorkflow(store, "owner", config, None)
        lead = workflow.intake(
            "owner",
            "fixture-event",
            {
                "name": "PRIVATE PERSON",
                "email": "fixture@example.test",
                "need": "PRIVATE NEED",
                "company": "PRIVATE COMPANY",
            },
            Evidence("owner", "lead.intake", "fixture-event", utc(now), {}),
        )
        action = workflow.propose_followup(
            lead["id"], "PRIVATE SUBJECT", "PRIVATE BODY", "fixture-followup", reply=False
        )
        second = workflow.intake(
            "owner",
            "fixture-missing",
            {"name": "PRIVATE OTHER"},
            Evidence("owner", "lead.intake", "fixture-missing", utc(now), {}),
        )
        store.grant("owner", "gmail.read", {"message_id": "PRIVATE-IMPORT-ID"}, now + 1200)
        workflow.intake(
            "gmail",
            "PRIVATE-IMPORT-ID",
            {"email": "imported@example.test", "need": "PRIVATE IMPORT"},
            Evidence("google", "gmail.read", "PRIVATE-IMPORT-ID", utc(now), {"coverage": "complete"}),
        )
        initial = store.task(action["id"])
        with store.read_db() as db:
            initial_actions = db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0]
        model = Model()
        pilot = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", daily_model_calls=20, allow_local_only=True
        )
        try:
            with browser(chrome, output, profile_prefix="vance-lead-queue-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ):

                def enter(lab):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=25,
                    )
                    if js("!document.getElementById('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js("""document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));
                         window.leadRequests=[];window.leadResponses=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type==='studio-lead-queue')leadResponses.push(v);}catch{}});
                         const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type==='studio-lead-queue')leadRequests.push(v);}catch{}return original.call(this,data);};""")
                    try:
                        until(
                            lambda: js(
                                "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled&&/^(Ready|Microphone unavailable|Getting the microphone ready)/.test(document.getElementById('status').textContent)"
                            ),
                            seconds=20,
                        )
                    except TimeoutError:
                        (output / "ready-failure.json").write_text(
                            json.dumps(
                                js(
                                    "({stage:document.body.dataset.stage,status:document.getElementById('status').textContent,send:document.getElementById('send').disabled})"
                                ),
                                indent=2,
                            ),
                            encoding="utf8",
                        )
                        screenshot("ready-failure")
                        raise

                def content():
                    return js("document.getElementById('studio-lead-queue-content').textContent")

                def open_queue():
                    click("#studio-lead-queue-open")
                    until(lambda: "fixture-leads" in (content() or ""), seconds=20)

                def send(text):
                    js(
                        f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                    click("#send")

                with room(pilot) as lab:
                    enter(lab)
                    until(
                        lambda: js(
                            "!document.getElementById('studio-lead-queue-control').hidden&&!document.getElementById('studio-lead-queue-open').disabled"
                        ),
                        seconds=20,
                    )
                    assert js(
                        "window.leadRequests.length===0&&document.getElementById('studio-lead-queue-panel').hidden"
                    )
                    click('[data-workspace-destination="activity"]')
                    open_queue()
                    encoded = js("JSON.stringify(window.leadResponses)")
                    for literal in (
                        "PRIVATE PERSON",
                        "PRIVATE NEED",
                        "PRIVATE COMPANY",
                        "PRIVATE SUBJECT",
                        "PRIVATE BODY",
                        "PRIVATE OTHER",
                        "PRIVATE IMPORT",
                        "PRIVATE-IMPORT-ID",
                        "fixture@example.test",
                        "imported@example.test",
                        lead["id"],
                        second["id"],
                        action["id"],
                    ):
                        assert literal not in encoded and literal not in content(), literal
                    assert (
                        "Owner intake enabled" in content()
                        and "Needs information" in content()
                        and "Review needed" in content()
                    )
                    assert "…" + lead["id"][-6:] in content() and "…" + action["id"][-6:] in content()
                    assert js(
                        "!document.querySelector('#studio-lead-queue-content button:not(.lead-intake-open),#studio-lead-queue-content a,#studio-lead-queue-content img,#studio-lead-queue-content script')&&Array.from(document.querySelectorAll('#studio-lead-queue-content .lead-intake-open')).every(x=>x.textContent==='Add owner lead'&&x.closest('li').textContent.includes('Owner intake enabled'))"
                    )
                    assert js("window.leadRequests.length===1&&window.leadResponses.length===1")
                    screenshot("lead-queue-desktop")
                    mark("explicit-owner-journal", no_private_fields=True, no_work_controls=True)
                    LeadWorkflow(store, "owner", {**config, "enabled": False}, None)
                    click("#studio-lead-queue-refresh")
                    until(lambda: "Older workflow revision" in (content() or ""), seconds=20)
                    assert "Disabled" in content() and "Owner intake unavailable" in content()
                    assert js("window.leadRequests.length===2")
                    old = js("window.leadResponses[0]")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    click('[data-workspace-destination="activity"]')
                    js(
                        "document.getElementById('studio-lead-queue-heading').scrollIntoView({block:'center'})"
                    )
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    screenshot("lead-queue-mobile")
                    mark("refresh-and-stale-revision", mobile_no_overflow=True)
                    send("Company on habitat")
                    until(
                        lambda: js(
                            "document.getElementById('studio-lead-queue-control').hidden&&document.getElementById('studio-lead-queue-panel').hidden&&document.getElementById('studio-lead-queue-content').children.length===0"
                        ),
                        seconds=20,
                    )
                    js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                    assert js(
                        "document.getElementById('studio-lead-queue-panel').hidden&&document.getElementById('studio-lead-queue-content').children.length===0"
                    )
                    until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
                    send("Company off")
                    until(
                        lambda: js(
                            "!document.getElementById('studio-lead-queue-control').hidden&&!document.getElementById('studio-lead-queue-open').disabled"
                        ),
                        seconds=20,
                    )
                    open_queue()
                    assert "Disabled" in content()
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-lead-queue-control').hidden&&document.getElementById('studio-lead-queue-content').children.length===0"
                        ),
                        seconds=20,
                    )
                    mark("private-scope-late-frame-return-end", scope_fenced=True)
                offline = build_owner_pilot(
                    {"state_directory": folder},
                    store,
                    model,
                    "owner",
                    daily_model_calls=20,
                    allow_local_only=True,
                    offline=True,
                )
                try:
                    with room(offline) as lab:
                        enter(lab)
                        assert js(
                            "document.getElementById('studio-lead-queue-control').hidden&&window.leadRequests.length===0"
                        )
                        screenshot("lead-queue-offline-hidden")
                        click("#leave")
                finally:
                    offline.close()
                mark("offline-hidden", offline_hidden=True)
        finally:
            pilot.close()
        assert not model.calls and store.task(action["id"]) == initial
        with store.read_db() as db:
            assert (
                db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == initial_actions
            )
            assert (
                db.execute(
                    "SELECT COUNT(*) FROM usage WHERE provider IN ('reasoning','reasoning-tokens')"
                ).fetchone()[0]
                == 0
            )
    markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
    assert (
        len(markers) == 1
        and markers[0].get("verified_closed") is True
        and markers[0].get("body_state") == "completed"
    ), markers
    if markers[0].get("mechanism") == "windows-child-job":
        assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
    mark("closed", complete=True, owner_browser_closed=True, task_unchanged=True, model_calls=0)
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

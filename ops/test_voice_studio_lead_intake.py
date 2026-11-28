"""Actual owner-local Chromium intake; only disposable synthetic journal writes."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_voice_studio_lead_queue import Model
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual authenticated Chromium, disposable owner-entered lead journal only",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-lead-intake-fixture-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3", clock=time.time)
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        config = {
            "workflow_id": "fixture-leads",
            "allowed_sources": ["owner"],
            "required_fields": ["email", "need"],
        }
        workflow = LeadWorkflow(store, "owner", config, None)
        LeadWorkflow(store, "owner", {**config, "workflow_id": "z-disabled", "enabled": False}, None)
        model = Model()
        pilot = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", daily_model_calls=20, allow_local_only=True
        )
        fields = {
            "name": "Synthetic <img src=x>",
            "email": "TEST-LEAD@EXAMPLE.TEST",
            "need": "Synthetic <script>literal</script>",
        }
        normalized = fields | {"email": fields["email"].lower()}
        private = list(fields.values()) + [normalized["email"]]

        def counts():
            with store.read_db() as db:
                return tuple(
                    db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in ("lead_records", "lead_actions", "tasks", "grants")
                )

        initial = counts()
        try:
            with (
                room(pilot) as lab,
                browser(chrome, output, profile_prefix="vance-lead-intake-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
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
                   window.intakeRequests=[];window.intakeResponses=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type.startsWith('studio-lead-intake-'))intakeResponses.push(v);}catch{}});
                   const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type.startsWith('studio-lead-intake-'))intakeRequests.push(v);}catch{}return original.call(this,data);};""")
                until(
                    lambda: js(
                        "document.body.dataset.stage==='room'&&!document.getElementById('studio-lead-queue-open').disabled"
                    ),
                    seconds=25,
                )
                assert counts() == initial and not js("intakeRequests.length")
                click('[data-workspace-destination="activity"]')
                click("#studio-lead-queue-open")
                until(lambda: js("document.querySelectorAll('.lead-intake-open').length===1"))
                assert js(
                    "document.querySelector('.lead-intake-open').closest('li').textContent.includes('fixture-leads')"
                )

                def preview():
                    click(".lead-intake-open")
                    until(lambda: js("document.querySelectorAll('.lead-intake-field input').length===3"))
                    js(
                        f"Array.from(document.querySelectorAll('.lead-intake-field input')).forEach((input,i)=>input.value={json.dumps(list(fields.values()))}[i])"
                    )
                    click(".lead-intake-form button.primary")
                    until(
                        lambda: js(
                            "document.querySelector('.lead-intake-form button.primary')?.textContent==='Save local lead'"
                        ),
                        seconds=20,
                    )
                    assert js(
                        f"{json.dumps(list(normalized.values()))}.every(x=>document.querySelector('.lead-intake-form').textContent.includes(x))"
                    )
                    assert js(
                        "!document.querySelector('.lead-intake-form img,.lead-intake-form script,.lead-intake-form a')"
                    )
                    assert counts()[0] <= initial[0] + 1 and not model.calls

                preview()
                assert counts() == initial
                js("document.querySelector('.lead-intake-form').scrollIntoView({block:'center'})")
                screenshot("lead-exact-review-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("document.querySelector('.lead-intake-form').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&document.querySelector('.lead-intake-form').scrollWidth<=document.querySelector('.lead-intake-form').clientWidth+1"
                )
                screenshot("lead-exact-review-mobile")
                old = js("intakeResponses.filter(x=>x.type==='studio-lead-intake-preview').at(-1)")
                click(".lead-intake-form .text-button")
                until(lambda: js("!document.querySelector('.lead-intake-form')"))
                js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                assert js("!document.querySelector('.lead-intake-form')") and counts() == initial
                rpc("Emulation.clearDeviceMetricsOverride")
                mark("explicit-literal-review-cancel-and-no-write", mobile_no_overflow=True)

                preview()
                click(".lead-intake-form button.primary")
                until(
                    lambda: js(
                        "document.getElementById('studio-lead-queue-status').textContent.includes('saved · Qualified')"
                    ),
                    seconds=20,
                )
                records = workflow.records()
                assert (
                    len(records) == 1
                    and records[0]["fields"] == normalized
                    and records[0]["stage"] == "qualified"
                )
                assert counts() == (initial[0] + 1, *initial[1:])
                assert js("!document.querySelector('.lead-intake-form')")
                result = js("intakeResponses.filter(x=>x.type==='studio-lead-intake-result').at(-1)")
                assert result["result"] == {
                    "status": "saved",
                    "lead_label": "…" + records[0]["id"][-6:],
                    "qualification": "qualified",
                }
                confirm = js("intakeRequests.filter(x=>x.type==='studio-lead-intake-confirm').at(-1)")
                assert set(confirm) == {"type", "request", "scope", "generation", "preview_request", "digest"}
                js(f"ws.send(JSON.stringify({json.dumps(confirm)}))")
                until(
                    lambda: js(
                        "intakeResponses.filter(x=>x.type==='studio-lead-intake-result').at(-1).result.status==='changed'"
                    )
                )
                assert counts() == (initial[0] + 1, *initial[1:])
                click("#studio-lead-queue-refresh")
                until(
                    lambda: js(
                        f"document.getElementById('studio-lead-queue-content').textContent.includes({json.dumps(result['result']['lead_label'])})"
                    )
                )
                assert js(
                    f"{json.dumps(private)}.every(x=>!document.body.textContent.includes(x)&&!JSON.stringify(localStorage).includes(x)&&!JSON.stringify(sessionStorage).includes(x))"
                )
                mark(
                    "exact-confirm-durable-saved-row-one-use-and-masked-refresh",
                    saved_rows=1,
                    duplicate_rejected=True,
                    external_actions=0,
                )

                preview()
                LeadWorkflow(store, "owner", config | {"enabled": False}, None)
                until(
                    lambda: js(
                        "!document.querySelector('.lead-intake-form')&&document.getElementById('studio-lead-queue-status').textContent.includes('expired or changed')"
                    ),
                    seconds=15,
                )
                assert counts() == (initial[0] + 1, *initial[1:])
                click("#studio-lead-queue-refresh")
                until(
                    lambda: js(
                        "document.getElementById('studio-lead-queue-content').textContent.includes('configuration revision 2')&&!document.querySelector('.lead-intake-open')"
                    )
                )
                LeadWorkflow(store, "owner", config, None)
                click("#studio-lead-queue-refresh")
                until(lambda: js("document.querySelectorAll('.lead-intake-open').length===1"))
                mark("config-drift-retires-preview-and-disabled-workflow-blocks")

                preview()
                js(
                    "window.intakeRequests.length=0;window.intakeResponses.length=0;document.getElementById('text').value='Company on habitat';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                )
                click("#send")
                until(
                    lambda: js(
                        "document.getElementById('studio-lead-queue-control').hidden&&!document.querySelector('.lead-intake-form')"
                    ),
                    seconds=20,
                )
                assert js(f"{json.dumps(private)}.every(x=>!document.body.textContent.includes(x))")
                assert counts() == (initial[0] + 1, *initial[1:])
                click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
                mark("private-turn-and-end-purge-without-save")
            with store.read_db() as db:
                audits = db.execute("SELECT detail FROM activity WHERE event='lead-intake'").fetchall()
                assert len(audits) == 1 and all(value not in audits[0][0] for value in private)
            assert counts() == (initial[0] + 1, *initial[1:]) and not model.calls
            markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
            assert (
                len(markers) == 1
                and markers[0]["verified_closed"] is True
                and markers[0]["body_state"] == "completed"
            )
            if markers[0]["mechanism"] == "windows-child-job":
                assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
            mark("closed", complete=True, model_calls=0, provider_calls=0, owner_browser_closed=True)
        finally:
            pilot.close()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

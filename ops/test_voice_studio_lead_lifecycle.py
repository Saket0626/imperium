"""Actual authenticated Chromium: exact correction/removal of synthetic never-linked leads."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot.contracts import Evidence, ProviderError
from imperium.pilot.leads import LeadWorkflow, owner_lead_tombstoned
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, utc
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot import studio_lead_intake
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
        "evidence": "actual authenticated owner-local Chromium; disposable journal only",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-lead-lifecycle-fixture-") as folder:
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
            "allowed_recipients": ["linked@example.test"],
        }
        workflow = LeadWorkflow(store, "owner", config, None)
        model = Model()
        pilot = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", daily_model_calls=20, allow_local_only=True
        )
        original = {
            "name": "Synthetic <img src=x>",
            "email": "original@example.test",
            "need": "Original synthetic note",
        }
        entered = {
            "name": "Corrected <script>literal</script>",
            "email": "REPLACEMENT@EXAMPLE.TEST",
            "need": "Corrected synthetic note",
        }
        corrected = entered | {"email": entered["email"].lower()}
        private = list(original.values()) + list(entered.values()) + [corrected["email"]]

        def create(fields):
            session = LocalVoiceSession(pilot, "owner")
            try:
                session.local_review_enabled = True
                scope = session.context_generation()
                slot = studio_lead_intake.prepare(
                    session, scope, session.generation, "fixture-leads", 1, fields
                )
                result = slot.confirm(session, scope, session.generation, slot.preview()["digest"])
                assert result["status"] == "saved"
                return next(row for row in workflow.records() if "…" + row["id"][-6:] == result["lead_label"])
            finally:
                session.close()

        lead = create(original)
        linked = create({"email": "linked@example.test", "need": "Linked synthetic"})
        task = workflow.propose_followup(
            linked["id"], "Linked synthetic", "No dispatch fixture", "linked", reply=False
        )
        with store.db() as db:
            db.execute("UPDATE tasks SET state='cancelled' WHERE id=?", (task["id"],))
        linked_task = store.task(task["id"])
        legacy = workflow.intake(
            "owner",
            "legacy-fixture",
            {"need": "Legacy local input"},
            Evidence(
                "owner", "lead.intake", "legacy-fixture", utc(store.clock()), {"source": "local-owner-input"}
            ),
        )

        def counts():
            with store.read_db() as db:
                return tuple(
                    db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in ("lead_records", "lead_actions", "tasks", "grants")
                )

        baseline = counts()
        try:
            with browser(chrome, output, profile_prefix="vance-lead-lifecycle-chrome-") as (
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
                      window.lifecycleRequests=[];window.lifecycleResponses=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type.startsWith('studio-lead-lifecycle-'))lifecycleResponses.push(v);}catch{}});
                      const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type.startsWith('studio-lead-lifecycle-'))lifecycleRequests.push(v);}catch{}return original.call(this,data);};""")
                    until(
                        lambda: js(
                            "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                        ),
                        seconds=25,
                    )

                def queue():
                    click('[data-workspace-destination="activity"]')
                    click("#studio-lead-queue-open")
                    until(
                        lambda: js(
                            "document.querySelector('#studio-lead-queue-content').textContent.includes('fixture-leads')"
                        )
                    )

                def inspect():
                    until(lambda: js("document.querySelectorAll('.lead-lifecycle-open').length===1"))
                    assert js(
                        f"document.querySelector('.lead-lifecycle-open').closest('li').textContent.includes({json.dumps('…' + lead['id'][-6:])})"
                    )
                    click(".lead-lifecycle-open")
                    until(lambda: js("document.querySelectorAll('.lead-lifecycle-form input').length===3"))

                def exact_review(change, values=None):
                    inspect()
                    if values:
                        js(
                            f"Array.from(document.querySelectorAll('.lead-lifecycle-form input')).forEach((input,i)=>input.value={json.dumps(list(values.values()))}[i])"
                        )
                        click(".lead-lifecycle-form button.primary")
                    else:
                        click(".lead-lifecycle-form button.danger-text")
                    button = "Save correction" if change == "correct" else "Remove local lead"
                    until(
                        lambda: js(
                            f"Array.from(document.querySelectorAll('.lead-lifecycle-form button')).some(x=>x.textContent==={json.dumps(button)})"
                        )
                    )
                    assert js(
                        "!document.querySelector('.lead-lifecycle-form img,.lead-lifecycle-form script,.lead-lifecycle-form a')"
                    )

                def leave():
                    if js("document.getElementById('studio-header-state').textContent!=='Session ended'"):
                        click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        )
                    )

                with room(pilot) as lab:
                    enter(lab)
                    queue()
                    assert js(f"{json.dumps(private)}.every(x=>!document.body.textContent.includes(x))")
                    assert counts() == baseline and not model.calls and not js("lifecycleRequests.length")
                    exact_review("correct", entered)
                    assert js(
                        f"{json.dumps(list(original.values()) + list(corrected.values()))}.every(x=>document.querySelector('.lead-lifecycle-form').textContent.includes(x))"
                    )
                    assert workflow.get(lead["id"])["fields"] == original
                    js("document.querySelector('.lead-lifecycle-form').scrollIntoView({block:'center'})")
                    screenshot("lead-correction-desktop")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("document.querySelector('.lead-lifecycle-form').scrollIntoView({block:'center'})")
                    assert js(
                        "document.documentElement.scrollWidth<=innerWidth&&document.querySelector('.lead-lifecycle-form').scrollWidth<=document.querySelector('.lead-lifecycle-form').clientWidth+1"
                    )
                    screenshot("lead-correction-mobile")
                    old = js("lifecycleResponses.filter(x=>x.type==='studio-lead-lifecycle-review').at(-1)")
                    click(".lead-lifecycle-form .text-button")
                    until(lambda: js("!document.querySelector('.lead-lifecycle-form')"))
                    js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                    assert js("!document.querySelector('.lead-lifecycle-form')") and counts() == baseline
                    rpc("Emulation.clearDeviceMetricsOverride")
                    mark("exact-current-and-corrected-preview-cancel-mobile", mobile_no_overflow=True)

                    exact_review("correct", entered)
                    click(".lead-lifecycle-form button.primary")
                    until(
                        lambda: js(
                            "document.getElementById('studio-lead-queue-status').textContent.includes('corrected · Qualified')"
                        )
                    )
                    actual = workflow.get(lead["id"])
                    assert (
                        actual["fields"] == corrected
                        and actual["evidence"] == lead["evidence"]
                        and actual["latest_evidence"]["data"]
                        == {"source": "local-owner-correction", "channel": "studio"}
                    )
                    assert counts() == baseline
                    confirm = js(
                        "lifecycleRequests.filter(x=>x.type==='studio-lead-lifecycle-confirm').at(-1)"
                    )
                    assert set(confirm) == {
                        "type",
                        "request",
                        "scope",
                        "generation",
                        "review_request",
                        "digest",
                    }
                    js(f"ws.send(JSON.stringify({json.dumps(confirm)}))")
                    until(
                        lambda: js(
                            "lifecycleResponses.filter(x=>x.type==='studio-lead-lifecycle-result').at(-1).result.status==='changed'"
                        )
                    )
                    click("#studio-lead-queue-refresh")
                    until(lambda: js("document.querySelectorAll('.lead-lifecycle-open').length===1"))
                    assert js(
                        f"{json.dumps(private)}.every(x=>!document.body.textContent.includes(x)&&!JSON.stringify(localStorage).includes(x)&&!JSON.stringify(sessionStorage).includes(x))"
                    )
                    mark(
                        "exact-correction-one-receipt-and-no-action",
                        correction_persisted=True,
                        duplicate_rejected=True,
                    )

                    exact_review("remove")
                    assert js(
                        "document.querySelector('.lead-lifecycle-form').textContent.includes('Existing backups or external information are not erased')"
                    )
                    LeadWorkflow(store, "owner", config | {"enabled": False}, None)
                    until(
                        lambda: js(
                            "!document.querySelector('.lead-lifecycle-form')&&document.getElementById('studio-lead-queue-status').textContent.includes('changed or expired')"
                        ),
                        seconds=15,
                    )
                    assert counts() == baseline
                    click("#studio-lead-queue-refresh")
                    until(
                        lambda: js(
                            "document.querySelectorAll('.lead-lifecycle-open').length===1&&!document.querySelector('.lead-intake-open')"
                        )
                    )
                    exact_review("remove")
                    js(
                        "lifecycleRequests.length=0;lifecycleResponses.length=0;document.getElementById('text').value='Company on habitat';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                    )
                    click("#send")
                    until(
                        lambda: js(
                            "document.getElementById('studio-lead-queue-control').hidden&&!document.querySelector('.lead-lifecycle-form')"
                        )
                    )
                    assert js(f"{json.dumps(private)}.every(x=>!document.body.textContent.includes(x))")
                    assert counts() == baseline
                    leave()
                    mark("config-drift-private-turn-and-end-retire-removal")

                with room(pilot) as lab:
                    enter(lab)
                    js(
                        "document.getElementById('text').value='Company off';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                    )
                    click("#send")
                    until(
                        lambda: js(
                            "!document.getElementById('studio-lead-queue-control').hidden&&!document.getElementById('studio-lead-queue-open').disabled"
                        ),
                        seconds=20,
                    )
                    queue()
                    exact_review("remove")
                    js("document.querySelector('.lead-lifecycle-form').scrollIntoView({block:'center'})")
                    screenshot("lead-removal-review-desktop")
                    click(".lead-lifecycle-form button.danger-text")
                    until(
                        lambda: js(
                            "document.getElementById('studio-lead-queue-status').textContent.includes('removed from active journal')"
                        )
                    )
                    assert counts() == (baseline[0] - 1, *baseline[1:])
                    click("#studio-lead-queue-refresh")
                    until(
                        lambda: js(
                            "document.getElementById('studio-lead-queue-content').textContent.includes('2 owner-entered leads shown')&&!document.querySelector('.lead-lifecycle-open')"
                        )
                    )
                    assert js(f"{json.dumps(private)}.every(x=>!document.body.textContent.includes(x))")
                    leave()
                    mark("explicit-disabled-workflow-removal-and-masked-refresh", removed_rows=1)

            assert (
                workflow.get(linked["id"])["fields"]["email"] == "linked@example.test"
                and workflow.get(legacy["id"])["fields"]["need"] == "Legacy local input"
            )
            assert (
                store.task(task["id"]) == linked_task
                and counts() == (baseline[0] - 1, *baseline[1:])
                and not model.calls
            )
            with store.read_db() as db:
                assert owner_lead_tombstoned(db, "owner", lead["id"])
                dump = "\n".join(db.iterdump())
                assert all(value not in dump for value in private)
                assert (
                    db.execute(
                        "SELECT COUNT(*) FROM activity WHERE event='studio-lead-lifecycle'"
                    ).fetchone()[0]
                    == 2
                )
            LeadWorkflow(store, "owner", config, None)
            try:
                workflow.intake(
                    "owner",
                    lead["source_event"],
                    original,
                    Evidence(
                        "owner",
                        "lead.intake",
                        lead["source_event"],
                        utc(store.clock()),
                        {"source": "local-owner-input"},
                    ),
                )
                raise AssertionError("deleted source replayed")
            except ProviderError as error:
                assert error.code == "lead-record-removed"
            assert counts() == (baseline[0] - 1, *baseline[1:])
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
                linked_history_unchanged=True,
                tombstone_replay_refused=True,
                model_calls=0,
                provider_calls=0,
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

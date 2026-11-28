"""Actual authenticated Chromium local lead draft; controlled synthetic clipboard only."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot import studio_lead_intake
from imperium.pilot.leads import LeadWorkflow
from imperium.pilot.local_voice import LocalVoiceSession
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
        "evidence": "actual authenticated owner-local Chromium, disposable lead journal and controlled clipboard API only",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-lead-followup-fixture-") as folder:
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
            "allowed_recipients": ["draft@example.test", "linked@example.test"],
        }
        workflow = LeadWorkflow(store, "owner", config, None)
        model = Model()
        pilot = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", daily_model_calls=20, allow_local_only=True
        )
        assert pilot.local_token_store is None and pilot.connector is None
        recipient, subject, body = (
            "draft@example.test",
            "Fixture <img src=x>",
            "Hello,\n\nLiteral <script>text</script> — ñ.\nThanks.",
        )
        literal = f"To: {recipient}\nSubject: {subject}\n\n{body}"
        private = [recipient, subject, body]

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

        lead = create({"name": "Synthetic lead", "email": recipient, "need": "Fixture request"})
        linked = create({"email": "linked@example.test", "need": "Fixture linked request"})
        unqualified = create({"email": recipient})
        prior_task = workflow.propose_followup(
            linked["id"], "Prior fixture", "Prior fixture body", "prior", reply=False
        )
        with store.db() as db:
            db.execute("UPDATE tasks SET state='cancelled' WHERE id=?", (prior_task["id"],))
        prior = store.task(prior_task["id"])

        def snapshot():
            with store.read_db() as db:
                return {
                    table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                    for table in ("lead_records", "lead_actions", "tasks", "grants")
                }

        baseline = snapshot()
        try:
            with browser(chrome, output, profile_prefix="vance-lead-followup-chrome-") as (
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
                      window.fixtureClipboardAttempts=[];window.fixtureClipboardWrites=[];window.fixtureClipboardDenied=false;
                      Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>{fixtureClipboardAttempts.push(text);if(fixtureClipboardDenied)throw new DOMException('Fixture denied','NotAllowedError');fixtureClipboardWrites.push(text);}}});
                      window.followupRequests=[];window.followupResponses=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type.startsWith('studio-lead-followup-'))followupResponses.push(v);}catch{}});
                      const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type.startsWith('studio-lead-followup-'))followupRequests.push(v);}catch{}return original.call(this,data);};""")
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

                def review():
                    until(lambda: js("document.querySelectorAll('.lead-followup-open').length===1"))
                    assert js(
                        f"document.querySelector('.lead-followup-open').closest('li').textContent.includes({json.dumps('…' + lead['id'][-6:])})"
                    )
                    click(".lead-followup-open")
                    until(lambda: js("!!document.querySelector('.lead-followup-form textarea')"))
                    assert js(
                        f"document.querySelector('.lead-followup-form').textContent.includes({json.dumps(recipient)})"
                    )
                    js(
                        f"document.querySelector('.lead-followup-form input').value={json.dumps(subject)};document.querySelector('.lead-followup-form textarea').value={json.dumps(body)}"
                    )
                    click(".lead-followup-form button.primary")
                    until(
                        lambda: js(
                            "document.querySelector('.lead-followup-form button.primary')?.textContent==='Copy draft'"
                        )
                    )
                    assert js(
                        f"document.querySelector('.lead-followup-literal').textContent==={json.dumps(literal)}&&!document.querySelector('.lead-followup-form a,.lead-followup-form img,.lead-followup-form script')"
                    )
                    assert js(
                        "!document.querySelector('.lead-followup-literal').dispatchEvent(new Event('copy',{bubbles:true,cancelable:true}))"
                    )

                def leave():
                    if js("document.getElementById('studio-header-state').textContent!=='Session ended'"):
                        click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        )
                    )

                def hidden():
                    return js("!document.querySelector('.lead-followup-form')")

                with room(pilot) as lab:
                    enter(lab)
                    queue()
                    assert js(f"{json.dumps(private)}.every(x=>!document.body.textContent.includes(x))")
                    assert js(
                        "document.querySelectorAll('.lead-followup-open').length===1&&!followupRequests.length&&!fixtureClipboardAttempts.length"
                    )
                    assert snapshot() == baseline and not model.calls
                    review()
                    assert not js("fixtureClipboardAttempts.length") and snapshot() == baseline
                    js("document.querySelector('.lead-followup-form').scrollIntoView({block:'center'})")
                    screenshot("followup-draft-desktop")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("document.querySelector('.lead-followup-form').scrollIntoView({block:'center'})")
                    assert js(
                        "document.documentElement.scrollWidth<=innerWidth&&document.querySelector('.lead-followup-form').scrollWidth<=document.querySelector('.lead-followup-form').clientWidth+1"
                    )
                    screenshot("followup-draft-mobile")
                    click(".lead-followup-form button.primary")
                    until(
                        lambda: js(
                            "document.getElementById('studio-lead-queue-status').textContent==='Copied local draft. Nothing was sent or saved in VANCE.'"
                        )
                    )
                    assert hidden() and js(
                        f"JSON.stringify(fixtureClipboardWrites)===JSON.stringify([{json.dumps(literal)}])"
                    )
                    request = js("followupRequests.filter(x=>x.type==='studio-lead-followup-release').at(-1)")
                    assert set(request) == {
                        "type",
                        "request",
                        "scope",
                        "generation",
                        "review_request",
                        "digest",
                    }
                    js(f"ws.send(JSON.stringify({json.dumps(request)}))")
                    until(
                        lambda: js(
                            "followupResponses.filter(x=>x.type==='studio-lead-followup-result').at(-1).result.status==='changed'"
                        )
                    )
                    assert (
                        hidden()
                        and js("fixtureClipboardWrites.length===1&&fixtureClipboardAttempts.length===1")
                        and snapshot() == baseline
                    )
                    rpc("Emulation.clearDeviceMetricsOverride")
                    mark(
                        "exact-local-draft-copy-without-google-or-work",
                        controlled_clipboard=True,
                        duplicate_rejected=True,
                        mobile_no_overflow=True,
                    )

                    review()
                    js("fixtureClipboardDenied=true")
                    click(".lead-followup-form button.primary")
                    until(
                        lambda: js(
                            "document.querySelector('.lead-followup-form')?.textContent.includes('Clipboard access was blocked')"
                        )
                    )
                    assert js(
                        f"document.querySelector('.lead-followup-literal').textContent==={json.dumps(literal)}&&document.querySelector('.lead-followup-literal').dispatchEvent(new Event('copy',{{bubbles:true,cancelable:true}}))&&!document.querySelector('.lead-followup-form button.primary')"
                    )
                    assert js("fixtureClipboardAttempts.length===2&&fixtureClipboardWrites.length===1")
                    screenshot("followup-manual-copy-fallback")
                    click(".lead-followup-form .text-button")
                    until(hidden)
                    assert snapshot() == baseline
                    js("fixtureClipboardDenied=false")
                    mark("denied-clipboard-manual-exact-literal-no-retry")

                    review()
                    old = js("followupResponses.filter(x=>x.type==='studio-lead-followup-review').at(-1)")
                    LeadWorkflow(store, "owner", config | {"enabled": False}, None)
                    until(
                        lambda: (
                            hidden()
                            and js(
                                "document.getElementById('studio-lead-queue-status').textContent.includes('changed or expired')"
                            )
                        ),
                        seconds=15,
                    )
                    js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                    assert hidden() and js("fixtureClipboardAttempts.length===2")
                    click("#studio-lead-queue-refresh")
                    until(
                        lambda: js(
                            "document.getElementById('studio-lead-queue-content').textContent.includes('configuration revision 2')&&!document.querySelector('.lead-followup-open')"
                        )
                    )
                    LeadWorkflow(store, "owner", config, None)
                    click("#studio-lead-queue-refresh")
                    review()
                    js(
                        "followupRequests.length=0;followupResponses.length=0;fixtureClipboardWrites.length=0;fixtureClipboardAttempts.length=0;document.getElementById('text').value='Company on habitat';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                    )
                    click("#send")
                    until(
                        lambda: hidden() and js("document.getElementById('studio-lead-queue-control').hidden")
                    )
                    assert js(
                        f"{json.dumps(private)}.every(x=>!document.body.textContent.includes(x)&&!JSON.stringify(localStorage).includes(x)&&!JSON.stringify(sessionStorage).includes(x))"
                    )
                    leave()
                    mark("configuration-drift-private-end-retire-no-copy")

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
                    assert hidden() and js(
                        f"{json.dumps(private)}.every(x=>!document.body.textContent.includes(x))"
                    )
                    review()
                    # Independently create a synthetic competing CLI proposal;
                    # the draft route must not change or dispatch it.
                    competitor = workflow.propose_followup(
                        lead["id"], "Competing fixture", "Competing fixture body", "competing", reply=False
                    )
                    after_competitor = snapshot()
                    until(
                        lambda: (
                            hidden()
                            and js(
                                "document.getElementById('studio-lead-queue-status').textContent.includes('changed or expired')"
                            )
                        ),
                        seconds=15,
                    )
                    assert js("!fixtureClipboardAttempts.length&&!fixtureClipboardWrites.length")
                    click("#studio-lead-queue-refresh")
                    until(
                        lambda: js(
                            "!document.querySelector('.lead-followup-open')&&document.getElementById('studio-lead-queue-content').textContent.includes('Follow-up proposed')"
                        )
                    )
                    assert (
                        snapshot() == after_competitor and store.task(competitor["id"])["state"] == "proposed"
                    )
                    leave()
                    mark("normal-rejoin-and-competing-link-retirement", linked_history_preserved=True)

            assert not model.calls and pilot.local_token_store is None and pilot.connector is None
            assert (
                store.task(prior_task["id"]) == prior
                and workflow.get(unqualified["id"])["stage"] == "needs_information"
            )
            with store.read_db() as db:
                dump = "\n".join(db.iterdump())
                assert subject not in dump and body not in dump
                assert not db.execute(
                    "SELECT 1 FROM activity WHERE event LIKE 'studio-lead-followup%' LIMIT 1"
                ).fetchone()
            assert snapshot() == after_competitor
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
                model_calls=0,
                provider_calls=0,
                draft_actions=0,
                draft_durable_rows=0,
                owner_browser_closed=True,
                os_clipboard_untouched=True,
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

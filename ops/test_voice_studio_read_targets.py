"""Actual authenticated Chromium saved-target chooser and exact reviewed read.

Three synthetic protected admissions. All remote-shaped reads are a local
fixture server after explicit ordinary Send + review; no real provider,
carrier, model or owner data. Browser ownership is independently bounded.
"""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot import google_contacts_provider as contacts, google_tasks_provider as tasks
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_offline_owner import LocalModel
from test_pilot_reasoning import Response
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_google_contacts_provider as contacts_fixture
import test_pilot_google_sheets_provider as sheets_fixture
import test_pilot_google_tasks_provider as tasks_fixture
import test_pilot_google_tasks_workflow as workflow


TARGETS = {
    "google-tasks-read": (tasks_fixture.LIST, "Prepare 10-task page", f"Read 10 tasks from Google Tasks list ID {tasks_fixture.LIST}"),
    "google-contacts-read": (contacts_fixture.RESOURCE, "Prepare contact read", f"Read Google Contacts resource {contacts_fixture.RESOURCE}"),
    "google-sheets-read": (sheets_fixture.FILE, "Prepare sheet metadata", f"Read Google Sheets metadata for spreadsheet ID {sheets_fixture.FILE}"),
}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    evidence = {"passed": False, "real_provider_requests": 0, "spend": 0, "stages": []}

    def mark(stage, **extra):
        evidence["stages"].append(stage)
        evidence.update(extra)
        (output / "report.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    test = workflow.TasksWorkflowTests()
    test.setUp()
    f, contact_test = test.f, test.peer
    sheets = contact_test.peer
    try:
        f.now = time.time()
        f.publish(expires_at=f.now + 3600)
        sheets.publish()
        contact_test.manager.publish(
            f.account, expected_revision=contact_test.manager.revision(f.account), expected_epoch=contact_test.epoch(),
            credentials={"subject": contacts_fixture.SUBJECT, "scopes": sorted(contacts.SCOPES),
                         "contacts": [{"resource_name": contacts_fixture.RESOURCE, "source_id": contacts_fixture.PIN}],
                         "access_token": contacts_fixture.TOKEN, "expires_at": f.now + 3600},
        )
        test.manager.publish(f.account, expected_revision=test.manager.revision(f.account), expected_epoch=test.epoch(), credentials=test.credentials())
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        peers_before = test.peers()

        def transport(endpoint, payload, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return f.reasoning.post(endpoint, json=payload, headers=headers, timeout=timeout)

        with (patch("imperium.pilot.reasoning._stream_local", side_effect=transport),
              browser(chrome, output, profile_prefix="vance-read-targets-chrome-") as (rpc, js, click, screenshot)):
            def enter(lab):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"), seconds=20)
                if js("!document.getElementById('studio-onboarding').hidden"):
                    click("#setup-skip")
                    js("document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.targetFrames=[];window.fixtureReplyTimings=[];ws.addEventListener('message',event=>{try{const value=JSON.parse(event.data);if(value.type==='reply'&&value.timing)window.fixtureReplyTimings.push(value.timing);}catch{}});const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const value=JSON.parse(data);if(value.type==='studio-read-targets')window.targetFrames.push(value);}catch{}return original.call(this,data);};")

            def ready_families(expected):
                until(lambda: js("Array.from(document.querySelectorAll('button[data-target-namespace]')).map(b=>b.dataset.targetNamespace).sort()") == sorted(expected) and js("Array.from(document.querySelectorAll('button[data-target-namespace]')).every(b=>!b.disabled)"), seconds=20)

            def selector(namespace):
                return f'button[data-target-namespace="{namespace}"]'

            def open_target(namespace):
                until(lambda: js(f"!!document.querySelector({json.dumps(selector(namespace))})&&!document.querySelector({json.dumps(selector(namespace))}).disabled"), seconds=15)
                count = js("window.targetFrames.length")
                click(selector(namespace))
                until(lambda: js("!document.getElementById('studio-read-targets').hidden&&document.querySelectorAll('#studio-read-target-list button').length>0"), seconds=15)
                sent = js("window.targetFrames.at(-1)")
                assert js("window.targetFrames.length") == count + 1
                assert sent["namespace"] == namespace and len(sent["request"]) == 24 and type(sent["scope"]) is int and type(sent["generation"]) is int
                identifier, _, _ = TARGETS[namespace]
                assert js(f"(()=>{{const panel=document.getElementById('studio-read-targets');return !panel.textContent.includes({json.dumps(identifier)})&&Array.from(panel.querySelectorAll('button')).every(b=>!b.getAttribute('aria-label')?.includes({json.dumps(identifier)}));}})()")
                return sent

            def operation(namespace):
                _, label, text = TARGETS[namespace]
                assert js(f"(()=>{{const b=[...document.querySelectorAll('#studio-read-target-list button')].find(x=>x.textContent==={json.dumps(label)}&&!x.disabled);if(!b)return false;b.click();return true;}})()")
                assert js(f"document.getElementById('text').value==={json.dumps(text)}&&document.activeElement.id==='text'&&document.getElementById('studio-read-targets').hidden&&document.getElementById('studio-read-target-list').childElementCount===0")

            def clear_text():
                js("document.getElementById('text').value='';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))")

            def send(text=None):
                until(lambda: js("!document.getElementById('send').disabled"))
                if text is not None:
                    js(f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))")
                click("#send")

            def leave():
                click("#leave")
                until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
                assert js("document.getElementById('studio-read-targets').hidden&&document.getElementById('studio-read-target-list').childElementCount===0&&document.getElementById('text').value===''" )

            def assert_hidden():
                assert js("document.getElementById('studio-read-targets').hidden&&document.getElementById('studio-read-target-list').childElementCount===0&&!document.querySelector('button[data-target-namespace]')")

            with test.server() as http:
                with room(f.pilot, lifetime=180) as lab:
                    enter(lab)
                    ready_families(TARGETS)
                    baseline = (test.action_count(), len(f.reasoning.calls), len(f.google_http.calls), len(http.calls))
                    assert js("window.targetFrames.length===0&&document.getElementById('studio-read-targets').hidden")
                    for namespace in ("google-contacts-read", "google-sheets-read"):
                        open_target(namespace)
                        js("window.staleTarget=document.querySelector('#studio-read-target-list button');document.getElementById('text').value='Keep my unsent message';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}));window.staleTarget.click()")
                        assert js("document.getElementById('text').value==='Keep my unsent message'&&document.querySelector('#studio-read-target-list button').disabled")
                        clear_text()
                        operation(namespace)
                        clear_text()
                    first = open_target("google-tasks-read")
                    js("document.getElementById('studio-read-targets').scrollIntoView({block:'center'})")
                    screenshot("read-targets-tasks-masked")
                    # Late earlier nonce/namespace cannot replace the current
                    # exact page, even if given a syntactically valid payload.
                    old = dict(first, request="f" * 24)
                    old_page = {"namespace": first["namespace"], "scope": first["scope"], "generation": first["generation"], "targets": [{"label": "List 1 · …t_42==", "commands": [{"label": "Prepare list metadata", "text": f"Read Google Tasks metadata for list ID {tasks_fixture.LIST}"}]}]}
                    js(f"window.VanceStudio.onMessage({json.dumps(old | {'page': old_page})})")
                    assert js("document.querySelectorAll('#studio-read-target-list button').length===2")
                    operation("google-tasks-read")
                    assert (test.action_count(), len(f.reasoning.calls), len(f.google_http.calls), len(http.calls)) == baseline
                    mark("all three exact protected targets, masked UI, no provider/model/task before explicit Send, nonempty composer and stale nonce fenced")
                    f.reasoning.response = Response({"reply": "", "action": {"name": tasks.TASKS_LIST, "arguments": {"tasklist_id": tasks_fixture.LIST, "max_results": 10}}})
                    review_started = time.perf_counter()
                    send()
                    try:
                        until(lambda: js("!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"), seconds=20)
                    except TimeoutError:
                        screenshot("read-targets-review-timeout")
                        mark("exact review timeout", diagnostic=js("({status:document.getElementById('status').textContent,thread:document.getElementById('thread').textContent,review:document.getElementById('studio-action-region').textContent,composer:document.getElementById('text').value})"), model_calls=len(f.reasoning.calls), actions=test.action_count(), http_calls=len(http.calls))
                        raise
                    with f.store.read_db() as db:
                        action_id = db.execute("SELECT id FROM tasks WHERE kind='action' ORDER BY created DESC LIMIT 1").fetchone()[0]
                    proposed = f.store.task(action_id)
                    assert proposed["state"] == "proposed" and proposed["args"]["name"] == tasks.TASKS_LIST
                    assert proposed["args"]["arguments"] == {"tasklist_id": tasks_fixture.LIST, "max_results": 10}
                    assert not http.calls and len(f.reasoning.calls) == baseline[1]
                    review_ready_ms = (time.perf_counter() - review_started) * 1000
                    timing = js("window.fixtureReplyTimings.at(-1)")
                    assert timing["planning_path"] == "tasks-exact-owner-read-review" and timing["model_ms"] == 0 and timing["host_planning_ms"] >= 0
                    screenshot("read-targets-exact-tasks-review")
                    click(".action-controls button.primary")
                    until(lambda: f.store.task(action_id)["state"] == "verified", seconds=25)
                    saved = f.store.task(action_id)
                    assert len(http.calls) == 5 and all(call["method"] == "GET" for call in http.calls)
                    assert http.calls[2]["path"] == tasks_fixture.PAGE_PATH and http.calls[2]["params"]["maxResults"] == ["10"]
                    assert saved["result"]["data"]["complete"] is False and saved["result"]["data"]["task_count"] == 1
                    mark("ordinary Send host-compiled exact unapproved 10-task read, approval executed five actual synthetic GETs, saved verified partial receipt", reviewed_requests=len(http.calls), explicit_send_model_calls=0, review_ready_ms=round(review_ready_ms, 3), exact_host_timing={key: timing[key] for key in ("planning_path", "model_ms", "host_planning_ms", "proposal_ms", "reasoning_and_proposal_ms")})

                    open_target("google-contacts-read")
                    js("window.staleTarget=document.querySelector('#studio-read-target-list button')")
                    send("Company on habitat")
                    until(lambda: js("document.getElementById('studio-read-connections').hidden"), seconds=20)
                    assert_hidden()
                    js("window.staleTarget.click()")
                    assert js("document.getElementById('text').value===''" )
                    send("Company off")
                    ready_families(TARGETS)
                    open_target("google-sheets-read")
                    js("window.staleTarget=document.querySelector('#studio-read-target-list button')")
                    click("#stop")
                    assert js("document.getElementById('studio-read-targets').hidden&&document.getElementById('studio-read-target-list').childElementCount===0")
                    js("window.staleTarget.click()")
                    assert js("document.getElementById('text').value===''" )
                    mark("private scope and interrupt close exact selection and reject stale clicks")
                    leave()

            # Offline profile never imports connected target admissions.
            offline_model = LocalModel()
            offline = build_owner_pilot({"state_directory": str(f.path)}, f.store, offline_model, f.account, daily_model_calls=20, allow_local_only=True, offline=True)
            try:
                with room(offline, lifetime=90) as lab:
                    enter(lab)
                    until(lambda: js("document.getElementById('studio-account-note').textContent.includes('offline')"))
                    assert_hidden()
                    assert js("window.targetFrames.length===0") and not offline_model.calls
                    leave()
            finally:
                offline.close()
            mark("fresh offline session contains no target controls or request")

            with room(f.pilot, lifetime=180) as lab:
                enter(lab)
                ready_families(TARGETS)
                open_target("google-tasks-read")
                js("window.staleTarget=document.querySelector('#studio-read-target-list button')")
                test.revoke()
                until(lambda: js("document.getElementById('studio-read-targets').hidden&&document.getElementById('studio-read-target-list').childElementCount===0"), seconds=20)
                js("window.staleTarget.click()")
                assert js("document.getElementById('text').value===''" )
                assert test.peers() == peers_before
                if js("document.getElementById('studio-header-state').textContent!=='Session ended'"):
                    leave()
            mark("revoke closes old target and preserves peer grants")

            with room(f.pilot, lifetime=180) as lab:
                enter(lab)
                ready_families(("google-contacts-read", "google-sheets-read"))
                open_target("google-sheets-read")
                js("window.staleTarget=document.querySelector('#studio-read-target-list button')")
                click("#priority")
                assert js("document.getElementById('studio-read-targets').hidden&&document.getElementById('studio-read-target-list').childElementCount===0")
                js("window.staleTarget.click()")
                assert js("document.getElementById('text').value===''" )
                leave()
            mark("fresh post-revoke peer targets, immediate priority mute and session exit fences", passed=True, synthetic_provider_gets=5)
    finally:
        test.doCleanups()
        (output / "report.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(evidence, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)

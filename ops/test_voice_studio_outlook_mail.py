"""Actual Chromium and disposable Outlook Mail Graph metadata fixture only."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot import outlook_mail_provider as outlook
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_offline_owner import LocalModel
from test_pilot_reasoning import Response
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_outlook_mail_provider as fixture
import test_pilot_outlook_mail_workflow as workflow


PRIVATE = (
    fixture.PRIVATE_FOLDER,
    fixture.PRIVATE_SUBJECT,
    fixture.PRIVATE_FROM,
    fixture.PRIVATE_ADDRESS,
    fixture.CONTINUATION,
)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    evidence = {"complete": False, "real_provider_calls": 0, "carrier_sends": 0, "spend": 0}

    def mark(**fields):
        evidence.update(fields)
        (output / "partial-report.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")

    test = workflow.OutlookWorkflowTests()
    test.setUp()
    f = test.f
    try:
        f.now = time.time()
        for item in (test.peer, test):
            item.manager.publish(
                f.account,
                expected_revision=item.manager.revision(f.account),
                expected_epoch=item.epoch(),
                credentials=item.credentials(),
            )
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        peer = test.peer.manager.load(f.account)
        before = test.manager.load(f.account)
        assert peer and before

        def transport(endpoint, payload, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return f.reasoning.post(endpoint, json=payload, headers=headers, timeout=timeout)

        def connect(lab, rpc, js, click):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=30,
            )
            click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
            )
            until(lambda: js("!document.getElementById('send').disabled"), seconds=30)

        def turn(prompt, js, click):
            until(lambda: js("!document.getElementById('send').disabled"), seconds=30)
            js(f"document.getElementById('text').value={json.dumps(prompt)}")
            click("#send")

        def leave(js, click):
            click("#leave")
            until(
                lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"),
                seconds=20,
            )

        def saved(js, state="Saved authorization"):
            return js(
                f"document.getElementById('studio-outlook')?.textContent==={json.dumps(state)}&&document.getElementById('studio-google-tasks')?.textContent==='Saved authorization'"
            )

        def absent(js):
            return js(f"{json.dumps(PRIVATE)}.every(value=>!document.body.textContent.includes(value))")

        def hidden(js):
            return absent(js) and js(
                "document.getElementById('studio-read-connections').hidden&&!document.getElementById('studio-outlook')&&!document.getElementById('studio-tasks').children.length"
            )

        def continuation_absent():
            journal = Path(f.store.path)
            return all(
                fixture.CONTINUATION.encode() not in path.read_bytes()
                for path in (journal, Path(str(journal) + "-wal"), Path(str(journal) + "-journal"))
                if path.is_file()
            )

        with (
            patch("imperium.pilot.reasoning._stream_local", side_effect=transport),
            test.server() as http,
            browser(chrome, output, profile_prefix="vance-outlook-chrome-") as (rpc, js, click, screenshot),
        ):
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js), seconds=25)
                js("document.getElementById('studio-read-connections').open=true")
                click('[data-setup-guide="outlook-mail"]')
                until(
                    lambda: js(
                        "document.getElementById('studio-connection-guide-body').textContent.includes('vance-outlook-mail-setup.ps1')"
                    )
                )
                guide = js("document.getElementById('studio-connection-guide-body').textContent")
                assert (
                    "Mail.ReadBasic" in guide and "-DiscoverFolders" in guide and "-ExactFolderIds" in guide
                )
                assert not http.calls
                screenshot("outlook-metadata-only-setup")
                mark(guide_no_provider=True, peer_saved=True)
                click("#studio-connection-guide-close")
                prior = len(f.reasoning.calls)
                turn(workflow.EXACT.replace(fixture.FOLDER, fixture.OTHER), js, click)
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes(\"isn't available under your separate saved Outlook Mail read authorization\")"
                    ),
                    seconds=20,
                )
                assert len(f.reasoning.calls) == prior and test.action_count() == 0 and not http.calls
                mark(unadmitted_no_model_provider=True)
                selector = 'button[data-target-namespace="outlook-mail-read"]'
                until(
                    lambda: js(
                        f"!!document.querySelector({json.dumps(selector)})&&!document.querySelector({json.dumps(selector)}).disabled"
                    ),
                    seconds=20,
                )
                click(selector)
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-targets').hidden&&document.querySelectorAll('#studio-read-target-list button').length===2"
                    ),
                    seconds=20,
                )
                assert js(
                    f"!document.getElementById('studio-read-targets').textContent.includes({json.dumps(fixture.FOLDER)})"
                )
                screenshot("outlook-masked-saved-folder")
                assert js(
                    "(()=>{const b=[...document.querySelectorAll('#studio-read-target-list button')].find(x=>x.textContent==='Prepare 5-message page'&&!x.disabled);if(!b)return false;b.click();return true;})()"
                )
                prepared = workflow.COUNT_FIRST.replace("Read 2", "Read 5")
                assert js(
                    f"document.getElementById('text').value==={json.dumps(prepared)}&&document.activeElement.id==='text'&&document.getElementById('studio-read-targets').hidden"
                )
                assert len(f.reasoning.calls) == prior and test.action_count() == 0 and not http.calls
                mark(saved_folder_copy_only=True)
                f.reasoning.response = Response(
                    {"reply": "", "action": {"name": outlook.MESSAGES_LIST, "arguments": fixture.PAGE_ARGS}}
                )
                # Explicit owner edit of prepared 5 to 2, then ordinary Send.
                turn(workflow.COUNT_FIRST, js, click)
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    ),
                    seconds=30,
                )
                payload = js(
                    "Object.fromEntries(Array.from(document.querySelectorAll('.action-payload > div'),e=>[e.querySelector('dt').textContent,e.querySelector('dd').textContent]))"
                )
                assert payload == {"folder id": fixture.FOLDER, "max results": "2"} and not http.calls, (
                    payload
                )
                action = js(
                    "document.getElementById('studio-action-region').innerText.match(/Action ID: ([a-f0-9]{32})/)[1]"
                )
                screenshot("outlook-exact-review")
                click(".action-controls button.primary")
                until(
                    lambda: js(
                        "document.querySelector('.action-result h4')?.textContent==='Verified receipt'"
                    ),
                    seconds=25,
                )
                assert js(
                    f"(()=>{{const receipt=document.querySelector('#studio-action-region section.action-result');const thread=document.getElementById('thread');return receipt.innerText.includes('partial result')&&{json.dumps(PRIVATE)}.every(value=>!receipt.textContent.includes(value)&&!thread.textContent.includes(value));}})()"
                )
                paths = [
                    fixture.ME_PATH,
                    fixture.ORG_PATH,
                    fixture.FOLDER_PATH,
                    fixture.PAGE_PATH,
                    fixture.FOLDER_PATH,
                    fixture.ME_PATH,
                    fixture.ORG_PATH,
                ]
                assert [call["path"] for call in http.calls] == paths
                valid = f.store.task(action)
                data = valid["result"]["data"]
                assert (
                    valid["state"] == "verified"
                    and data["complete"] is False
                    and data["bodies_retrieved"] is False
                    and data["recipient_authorized"] is False
                )
                assert fixture.CONTINUATION not in json.dumps(valid) and continuation_absent()
                mark(
                    exact_review=True,
                    exact_graph_gets=7,
                    receipt_counts_only=True,
                    continuation_not_retained=True,
                )
                until(
                    lambda: js(
                        "Boolean(document.querySelector('#studio-tasks .task-state[data-state=verified]')&&document.querySelector('#studio-tasks .task-detail-toggle'))"
                    ),
                    seconds=20,
                )
                click("#studio-tasks .task-detail-toggle")
                until(
                    lambda: js(
                        "Boolean(document.querySelector('#studio-tasks .task-detail .source-preview h3'))"
                    ),
                    seconds=20,
                )
                assert js(
                    f"(()=>{{const p=document.querySelector('#studio-tasks .task-detail .source-preview');return {json.dumps(PRIVATE[:4])}.every(value=>p.textContent.includes(value))&&p.textContent.includes('Partial')&&p.textContent.includes('No message bodies')&&!p.querySelector('img,script,a,button');}})()"
                )
                screenshot("outlook-inert-basic-metadata")
                for literal in PRIVATE:
                    assert literal not in json.dumps(f.reasoning.calls) and literal not in json.dumps(
                        f.store.history(f.account, for_reasoning=True)
                    )
                mark(inert_activity=True, no_raw_model=True)
                turn("Company on habitat", js, click)
                until(lambda: hidden(js), seconds=20)
                screenshot("outlook-private-hidden")
                mark(private_hidden=True)
                turn("Company off", js, click)
                until(lambda: saved(js), seconds=20)
                leave(js, click)
            model = LocalModel()
            offline = build_owner_pilot(
                {"state_directory": str(f.path)},
                f.store,
                model,
                f.account,
                daily_model_calls=30,
                allow_local_only=True,
                offline=True,
            )
            try:
                with (
                    patch(
                        "requests.Session.send",
                        side_effect=AssertionError("unexpected offline provider call"),
                    ) as outbound,
                    room(offline) as lab,
                ):
                    connect(lab, rpc, js, click)
                    assert hidden(js)
                    turn(workflow.EXACT, js, click)
                    until(
                        lambda: js(
                            "document.getElementById('thread').textContent.includes(\"can't access connected apps\")"
                        ),
                        seconds=20,
                    )
                    assert not model.calls and hidden(js) and outbound.call_count == 0
                    leave(js, click)
            finally:
                offline.close()
            assert test.manager.load(f.account) == before and test.peer.manager.load(f.account) == peer
            mark(offline_hidden=True, no_offline_model_provider=True)
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js), seconds=20)
                js("document.getElementById('studio-read-connections').open=true")
                click('#studio-read-connection-list button[data-namespace="outlook-mail-read"]')
                until(lambda: js("!document.getElementById('studio-read-connection-confirm').disabled"))
                click("#studio-read-connection-confirm")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=25,
                )
                assert absent(js)
            assert (
                test.manager.load(f.account) is None
                and f.store.task(action)["result"] is None
                and test.peer.manager.load(f.account) == peer
            )
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js, "Not connected"), seconds=20)
                assert absent(js)
                screenshot("outlook-revoked-peer-preserved")
                leave(js, click)
            assert [call["path"] for call in http.calls] == paths and continuation_absent()
            mark(revocation_removes_result=True, tasks_peer_preserved=True, body_completed=True)
        markers = list(output.glob("browser-ownership-*.json"))
        assert len(markers) == 1
        owned = json.loads(markers[0].read_text())
        assert owned["verified_closed"] and owned["state"] == "closed" and owned["body_state"] == "completed"
        if owned["mechanism"] == "windows-child-job":
            assert (
                owned["after"]["active"] == 0
                and owned["root_wait"] == 0
                and owned["root_exit_code"] == 0
                and not owned["forced_job_termination"]
            )
        assert not f.sent and not f.google_http.calls
        mark(complete=True, owned_closure_verified=True)
        (output / "report.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        return evidence
    finally:
        test.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    inputs = parser.parse_args()
    print(json.dumps(run(inputs.chrome, inputs.output), indent=2))

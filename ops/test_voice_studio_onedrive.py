"""Actual authenticated Chromium and fixed synthetic OneDrive REST queries."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_exact_owner_reads import NoReadyModel
from test_pilot_offline_owner import LocalModel
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_onedrive_provider as fixture
import test_pilot_onedrive_workflow as workflow


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    result = {
        "complete": False,
        "evidence": "actual authenticated Chromium; synthetic OneDrive read HTTP only; no carrier/model/mic",
        "stages": [],
    }

    def mark(stage, **fields):
        result["stages"].append(stage)
        result.update(fields)
        (output / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    test = workflow.OneDriveWorkflowTests()
    test.setUp()
    f = test.f
    try:
        f.now = time.time()
        for case in (test.peer, test):
            case.manager.publish(
                f.account,
                expected_revision=case.manager.revision(f.account),
                expected_epoch=case.epoch(),
                credentials=case.credentials(),
            )
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        f.pilot.reasoner = NoReadyModel()
        f.pilot.daily_model_calls = 0
        peer = test.peer.manager.load(f.account)
        prior = test.manager.load(f.account)
        private = [
            fixture.PRIVATE_FOLDER,
            fixture.PRIVATE_TITLE,
            fixture.TOKEN,
            fixture.SUBJECT,
            fixture.TENANT,
            fixture.DRIVE,
            fixture.PRIVATE_OWNER,
            fixture.PRIVATE_PARENT,
            fixture.PRIVATE_PATH,
            fixture.PRIVATE_HASH,
            fixture.NEXT,
        ]

        def connect(lab, rpc, js, click):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!document.getElementById('studio-onboarding').hidden"):
                click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.fixtureReplyTimings=[];ws.addEventListener('message',event=>{try{const value=JSON.parse(event.data);if(value.type==='reply'&&value.timing)window.fixtureReplyTimings.push(value.timing);}catch{}});"
            )
            until(lambda: js("!document.getElementById('send').disabled"), seconds=20)

        def turn(text, js, click):
            until(lambda: js("!document.getElementById('send').disabled"))
            js(f"document.getElementById('text').value={json.dumps(text)}")
            click("#send")

        def leave(js, click):
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))

        def saved(js, state="Saved authorization"):
            return js(
                f"document.getElementById('studio-onedrive')?.textContent==={json.dumps(state)}&&document.getElementById('studio-asana')?.textContent==='Saved authorization'"
            )

        def absent(js, values=private):
            return js(f"{json.dumps(values)}.every(x=>!document.body.textContent.includes(x))")

        def hidden(js):
            return js(
                "document.getElementById('studio-read-connections').hidden&&!document.getElementById('studio-onedrive')&&!document.getElementById('studio-tasks').children.length"
            )

        with (
            test.server() as http,
            browser(chrome, output, profile_prefix="vance-onedrive-chrome-") as (rpc, js, click, screenshot),
        ):
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js))
                js("document.getElementById('studio-read-connections').open=true")
                until(
                    lambda: js(
                        "!!document.querySelector('button[data-setup-guide=onedrive]')&&!document.querySelector('button[data-setup-guide=onedrive]').disabled"
                    )
                )
                click("button[data-setup-guide=onedrive]")
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                copy = js("document.getElementById('studio-connection-guide-body').textContent")
                assert all(
                    x in copy
                    for x in (
                        "Files.Read",
                        "User.Read",
                        "-ExactItemIds",
                        "http://localhost/vance-onedrive",
                    )
                ), copy
                screenshot("onedrive-setup")
                click("#studio-connection-guide-close")
                assert not http.calls
                mark("independent owner-local setup guide and existing drive registration, no provider I/O")
                turn(workflow.EXACT + " and Asana", js, click)
                until(
                    lambda: js(
                        "!document.getElementById('send').disabled&&document.getElementById('thread').querySelectorAll('.entry').length>=2"
                    )
                )
                assert test.action_count() == 0 and not http.calls and f.pilot.reasoner.calls == 0
                selector = 'button[data-target-namespace="onedrive-read"]'
                until(
                    lambda: js(
                        f"!!document.querySelector({json.dumps(selector)})&&!document.querySelector({json.dumps(selector)}).disabled"
                    )
                )
                click(selector)
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-targets').hidden&&document.querySelectorAll('#studio-read-target-list button').length===3"
                    )
                )
                assert js(
                    f"!document.getElementById('studio-read-targets').textContent.includes({json.dumps(fixture.FOLDER)})"
                )
                js("document.getElementById('studio-read-targets').scrollIntoView({block:'center'})")
                screenshot("onedrive-masked-selector")
                click("#studio-read-target-list .read-target-row:last-child button:nth-of-type(2)")
                assert js(
                    f"document.getElementById('text').value==={json.dumps(workflow.EXACT.replace('limit 2', 'limit 10'))}&&document.activeElement.id==='text'&&document.getElementById('studio-read-targets').hidden"
                )
                assert test.action_count() == 0 and not http.calls and f.pilot.reasoner.calls == 0
                mark("compound refused; masked admitted file/folder chooser opens editable exact request")
                js(
                    f"document.getElementById('text').value={json.dumps(workflow.EXACT)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                start = time.perf_counter()
                click("#send")
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    ),
                    seconds=20,
                )
                elapsed = (time.perf_counter() - start) * 1000
                timing = js("window.fixtureReplyTimings.at(-1)")
                assert (
                    timing["planning_path"] == "onedrive-exact-owner-read-review"
                    and timing["model_ms"] == 0
                    and f.pilot.reasoner.calls == 0
                )
                payload = js(
                    "Object.fromEntries(Array.from(document.querySelectorAll('.action-payload > div'),e=>[e.querySelector('dt').textContent,e.querySelector('dd').textContent]))"
                )
                assert payload == {"item id": fixture.FOLDER, "max results": "2"}, payload
                assert list(payload) == ["item id", "max results"]
                assert not http.calls
                action = js(
                    "document.getElementById('studio-action-region').innerText.match(/Action ID: ([a-f0-9]{32})/)[1]"
                )
                screenshot("onedrive-exact-review")
                click(".action-controls button.primary")
                until(
                    lambda: js(
                        "document.querySelector('.action-result h4')?.textContent==='Verified receipt'"
                    ),
                    seconds=25,
                )
                assert js(
                    "document.querySelector('#studio-action-region section.action-result').textContent.includes('reported another page')&&document.querySelector('#studio-action-region section.action-result').textContent.includes('complete folder inventory')"
                )
                assert js(
                    f"(()=>{{const receipt=document.querySelector('#studio-action-region section.action-result'),thread=document.getElementById('thread');return {json.dumps(private)}.every(x=>!receipt.textContent.includes(x)&&!thread.textContent.includes(x))}})()"
                )
                assert [row["path"] for row in http.calls] == [
                    fixture.ME_PATH,
                    fixture.ORG_PATH,
                    fixture.DRIVE_PATH,
                    fixture.FOLDER_PATH,
                    fixture.PAGE_PATH,
                    fixture.FOLDER_PATH,
                    fixture.DRIVE_PATH,
                    fixture.ME_PATH,
                    fixture.ORG_PATH,
                ]
                data = f.store.task(action)["result"]["data"]
                assert (
                    data["item_count"] == 1
                    and not data["complete"]
                    and data["coverage"]["continuation_reported"]
                )
                mark(
                    "exact review; nine fixed Graph metadata GETs after approval only; counts-only partial receipt",
                    review_ready_ms=round(elapsed, 3),
                    model_calls=0,
                    fixture_read_calls=9,
                )
                until(
                    lambda: js(
                        "Boolean(document.querySelector('#studio-tasks .task-state[data-state=verified]')&&document.querySelector('#studio-tasks .task-detail-toggle'))"
                    )
                )
                click("#studio-tasks .task-detail-toggle")
                until(
                    lambda: js(
                        "Boolean(document.querySelector('#studio-tasks .task-detail .source-preview h3'))"
                    )
                )
                assert js(
                    f"(()=>{{const p=document.querySelector('#studio-tasks .source-preview');return p.textContent.includes({json.dumps(fixture.PRIVATE_FOLDER)})&&p.textContent.includes({json.dumps(fixture.PRIVATE_TITLE)})&&p.textContent.includes('9007199254740993 bytes')&&p.textContent.includes('reported another page')&&p.textContent.includes('not instructions or authority')&&!p.querySelector('img,script,button,a')}})()"
                )
                assert fixture.PRIVATE_TITLE not in json.dumps(f.store.history(f.account, for_reasoning=True))
                js("document.querySelector('#studio-tasks .source-preview').scrollIntoView({block:'center'})")
                screenshot("onedrive-partial-inert-activity")
                mark("literal inert authenticated Activity; no provider source in ordinary chat/model")
                turn("Company on habitat", js, click)
                until(lambda: hidden(js))
                assert absent(js)
                turn("Company off", js, click)
                until(lambda: saved(js))
                leave(js, click)
                mark("private Company and normal context isolation")
            offline_model = LocalModel()
            offline = build_owner_pilot(
                {"state_directory": str(f.path)},
                f.store,
                offline_model,
                f.account,
                daily_model_calls=30,
                allow_local_only=True,
                offline=True,
            )
            try:
                with (
                    patch(
                        "requests.Session.send", side_effect=AssertionError("offline provider call")
                    ) as outbound,
                    room(offline) as lab,
                ):
                    connect(lab, rpc, js, click)
                    assert hidden(js) and absent(js)
                    turn(workflow.EXACT, js, click)
                    until(
                        lambda: js(
                            "document.getElementById('thread').textContent.includes(\"can't access connected apps\")"
                        )
                    )
                    assert not offline_model.calls
                    outbound.assert_not_called()
                    leave(js, click)
            finally:
                offline.close()
            assert test.manager.load(f.account) == prior and test.peer.manager.load(f.account) == peer
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js))
                js("document.getElementById('studio-read-connections').open=true")
                click('#studio-read-connection-list button[data-namespace="onedrive-read"]')
                until(lambda: js("!document.getElementById('studio-read-connection-confirm').disabled"))
                click("#studio-read-connection-confirm")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
                assert absent(js)
            assert (
                test.manager.load(f.account) is None
                and f.store.task(action)["result"] is None
                and test.peer.manager.load(f.account) == peer
            )
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js, "Not connected"))
                assert absent(js)
                screenshot("onedrive-revoked-asana-preserved")
                leave(js, click)
            assert [row["path"] for row in http.calls] == [
                fixture.ME_PATH,
                fixture.ORG_PATH,
                fixture.DRIVE_PATH,
                fixture.FOLDER_PATH,
                fixture.PAGE_PATH,
                fixture.FOLDER_PATH,
                fixture.DRIVE_PATH,
                fixture.ME_PATH,
                fixture.ORG_PATH,
            ]
            mark("offline and exact revoke preserve Asana; no replay or provider calls")
        owned = json.loads(next(output.glob("browser-ownership-*.json")).read_text())
        assert (
            owned["verified_closed"]
            and owned["body_state"] == "completed"
            and owned["after"]["active"] == 0
            and owned["root_exit_code"] == 0
            and not owned["forced_job_termination"]
        )
        assert not f.sent and not f.google_http.calls
        mark(
            "strict graceful browser closure",
            complete=True,
            owned_before=owned["before"]["active"],
            owned_after=0,
            real_provider_calls=0,
            carrier_sends=0,
            spend=0,
        )
    finally:
        test.doCleanups()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)

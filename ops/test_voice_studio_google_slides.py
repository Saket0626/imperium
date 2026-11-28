"""Actual owned Chromium with exact disposable Google Slides read GETs."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_offline_owner import LocalModel
from test_pilot_exact_owner_reads import NoReadyModel
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_google_slides_provider as fixture
import test_pilot_google_slides_workflow as workflow


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "evidence": "actual authenticated Chromium; synthetic Google Slides HTTP only; no native model or audio",
        "stages": [],
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    test = workflow.SlidesWorkflowTests()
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
        # Prove even a model with zero available quota cannot affect exact
        # read review. Company mode entry and offline fallback are host paths.
        f.pilot.reasoner = NoReadyModel()
        f.pilot.daily_model_calls = 0
        peer = test.peer.manager.load(f.account)
        before = test.manager.load(f.account)

        def book_hidden(js):
            return js(
                "document.getElementById('studio-read-connections').hidden&&!document.getElementById('studio-slides')&&!document.getElementById('studio-tasks').children.length"
            )

        def absent(js):
            return js(
                f"{json.dumps([fixture.PRIVATE_TEXT, fixture.PRIVATE_TITLE])}.every(value=>!document.body.textContent.includes(value))"
            )

        def connect(lab, rpc, js, click):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=30,
            )
            if js("!document.getElementById('studio-onboarding').hidden"):
                click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.fixtureReplyTimings=[];ws.addEventListener('message',event=>{try{const value=JSON.parse(event.data);if(value.type==='reply'&&value.timing)window.fixtureReplyTimings.push(value.timing);}catch{}});"
            )
            until(lambda: js("!document.getElementById('send').disabled"), seconds=30)

        def turn(text, js, click):
            until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
            js(f"document.getElementById('text').value={json.dumps(text)}")
            click("#send")

        def leave(js, click):
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))

        def saved(js, state="Saved authorization"):
            return js(
                f"document.getElementById('studio-slides')?.textContent==={json.dumps(state)}&&document.getElementById('studio-dropbox')?.textContent==='Saved authorization'"
            )

        with (
            test.server() as http,
            browser(chrome, output, profile_prefix="vance-slides-chrome-") as (rpc, js, click, screenshot),
        ):
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js), seconds=20)
                js("document.getElementById('studio-read-connections').open=true")
                until(
                    lambda: js(
                        "!!document.querySelector('button[data-setup-guide=google-slides]')&&!document.querySelector('button[data-setup-guide=google-slides]').disabled"
                    ),
                    seconds=20,
                )
                click("button[data-setup-guide=google-slides]")
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                guide = js("document.getElementById('studio-connection-guide-body').textContent")
                assert (
                    all(
                        s in guide
                        for s in ("presentations.readonly", "-PickPages", "-MetadataOnly", "-PageId")
                    )
                    and not http.calls
                )
                screenshot("slides-owner-setup")
                click("#studio-connection-guide-close")
                mark("setup guide describes exact local separate consent only")

                turn(workflow.EXACT.replace(fixture.PAGE, fixture.SECOND), js, click)
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes('separate saved Google Slides read authorization')"
                    ),
                    seconds=20,
                )
                assert f.pilot.reasoner.calls == 0 and test.action_count() == 0 and not http.calls
                selector = 'button[data-target-namespace="google-slides-read"]'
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
                    f"(()=>{{const p=document.getElementById('studio-read-targets');return {json.dumps([fixture.PRESENTATION, fixture.OTHER, fixture.PAGE])}.every(x=>!p.textContent.includes(x))}})()"
                )
                screenshot("slides-masked-saved-presentation")
                assert js(
                    "(()=>{const b=[...document.querySelectorAll('#studio-read-target-list button')].find(x=>x.textContent==='Prepare saved page 1 text'&&!x.disabled);if(!b)return false;b.click();return true;})()"
                )
                assert js(
                    f"document.getElementById('text').value==={json.dumps(workflow.EXACT)}&&document.activeElement.id==='text'&&document.getElementById('studio-read-targets').hidden"
                )
                assert f.pilot.reasoner.calls == 0 and test.action_count() == 0 and not http.calls
                mark("wrong page refused, masked exact saved presentation and page copy only")
                start = time.perf_counter()
                click("#send")
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    ),
                    seconds=20,
                )
                review_ms = (time.perf_counter() - start) * 1000
                timing = js("window.fixtureReplyTimings.at(-1)")
                assert timing["planning_path"] == "slides-exact-owner-read-review" and timing["model_ms"] == 0
                assert f.pilot.reasoner.calls == 0 and not http.calls
                payload = js(
                    "Object.fromEntries(Array.from(document.querySelectorAll('.action-payload > div'),e=>[e.querySelector('dt').textContent,e.querySelector('dd').textContent]))"
                )
                assert payload == {"presentation id": fixture.PRESENTATION, "page id": fixture.PAGE}, payload
                action = js(
                    "document.getElementById('studio-action-region').innerText.match(/Action ID: ([a-f0-9]{32})/)[1]"
                )
                screenshot("slides-exact-review")
                click(".action-controls button.primary")
                until(
                    lambda: js(
                        "document.querySelector('.action-result h4')?.textContent==='Verified receipt'"
                    ),
                    seconds=25,
                )
                assert js(
                    "document.querySelector('.action-result').textContent.includes('direct shape text only')&&document.querySelector('.action-result').textContent.includes('did not provide a revision ID')"
                )
                assert js(
                    f"(()=>{{const receipt=document.querySelector('#studio-action-region section.action-result'),thread=document.getElementById('thread');return {json.dumps([fixture.PRIVATE_TEXT, fixture.PRIVATE_TITLE])}.every(x=>!receipt.textContent.includes(x)&&!thread.textContent.includes(x))}})()"
                )
                # Existing exact owner-authenticated structured receipt is
                # collapsed and inert; routine receipt/chat must be counts only.
                assert js(
                    "(()=>{const raw=document.querySelector('#studio-action-region details.action-result');return !!raw&&!raw.open&&!raw.querySelector('img,script,a,button')})()"
                )
                assert [row["path"] for row in http.calls] == [
                    fixture.IDENTITY_PATH,
                    fixture.META_PATH,
                    fixture.PAGE_PATH,
                    fixture.META_PATH,
                    fixture.IDENTITY_PATH,
                ]
                data = f.store.task(action)["result"]["data"]
                assert (
                    data["complete"] is False
                    and data["page"]["runs"][0]["text"]["text"] == fixture.PRIVATE_TEXT
                )
                mark(
                    "exact review, zero model, five read-only GETs after approval, partial counts receipt",
                    review_ready_ms=round(review_ms, 3),
                    exact_model_calls=0,
                    provider_fixture_gets=5,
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
                    f"(()=>{{const p=document.querySelector('#studio-tasks .task-detail .source-preview');return p.textContent.includes({json.dumps(fixture.PRIVATE_TITLE)})&&p.textContent.includes({json.dumps(fixture.PRIVATE_TEXT)})&&p.textContent.includes('Partial: direct top-level shape text only')&&!p.querySelector('img,script,a,button')}})()"
                )
                assert fixture.PRIVATE_TEXT not in json.dumps(f.store.history(f.account, for_reasoning=True))
                screenshot("slides-inert-text-activity")
                mark("literal partial page Activity; no markup execution, no raw model history")
                turn("Company on habitat", js, click)
                until(lambda: book_hidden(js))
                assert absent(js)
                turn("Company off", js, click)
                until(lambda: saved(js))
                leave(js, click)
                mark("Company privacy transition")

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
                    assert book_hidden(js) and absent(js)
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
            assert test.manager.load(f.account) == before and test.peer.manager.load(f.account) == peer
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js))
                js("document.getElementById('studio-read-connections').open=true")
                click('#studio-read-connection-list button[data-namespace="google-slides-read"]')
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
                screenshot("slides-revoked-peer-saved")
                leave(js, click)
            assert len(http.calls) == 5
            mark("offline no model/provider, local revoke removes result and preserves Dropbox")
        owned = json.loads(next(output.glob("browser-ownership-*.json")).read_text())
        assert (
            owned["verified_closed"]
            and owned["body_state"] == "completed"
            and owned["root_exit_code"] == 0
            and owned["after"]["active"] == 0
            and not owned["forced_job_termination"]
        )
        assert not f.sent and not f.google_http.calls
        mark(
            "strict graceful browser closure",
            complete=True,
            owned_closure=owned["after"]["active"],
            real_provider_calls=0,
            carrier_sends=0,
            spend=0,
        )
    finally:
        test.doCleanups()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)

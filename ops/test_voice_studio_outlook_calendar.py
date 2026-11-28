"""Actual authenticated Chromium with a synthetic exact Outlook Calendar page."""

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
import test_pilot_outlook_calendar_provider as fixture
import test_pilot_outlook_calendar_workflow as workflow


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    result = {
        "complete": False,
        "evidence": "actual authenticated Chromium; synthetic Graph HTTP only; no native model, mic or carrier",
        "stages": [],
    }

    def mark(stage, **fields):
        result["stages"].append(stage)
        result.update(fields)
        (output / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    test = workflow.OutlookCalendarWorkflowTests()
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
        before = test.manager.load(f.account)
        private_literals = [fixture.PRIVATE_SUBJECT, fixture.CONTINUATION, "PRIVATE_CONTINUATION"]
        retrieved = [fixture.PRIVATE_CALENDAR, fixture.NORMAL]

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
                f"document.getElementById('studio-outlook-calendar')?.textContent==={json.dumps(state)}&&document.getElementById('studio-slides')?.textContent==='Saved authorization'"
            )

        def hidden(js):
            return js(
                "document.getElementById('studio-read-connections').hidden&&!document.getElementById('studio-outlook-calendar')&&!document.getElementById('studio-tasks').children.length"
            )

        def absent(js, values):
            return js(f"{json.dumps(values)}.every(x=>!document.body.textContent.includes(x))")

        with (
            test.server() as http,
            browser(chrome, output, profile_prefix="vance-outlook-calendar-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js))
                js("document.getElementById('studio-read-connections').open=true")
                guide = "button[data-setup-guide=outlook-calendar]"
                until(
                    lambda: js(
                        f"!!document.querySelector({json.dumps(guide)})&&!document.querySelector({json.dumps(guide)}).disabled"
                    )
                )
                click(guide)
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                copy = js("document.getElementById('studio-connection-guide-body').textContent")
                assert (
                    all(
                        v in copy
                        for v in (
                            "Calendars.ReadBasic",
                            "-DiscoverCalendars",
                            "-ExactCalendarIds",
                            "http://localhost/vance-outlook-calendar",
                        )
                    )
                    and not http.calls
                )
                screenshot("outlook-calendar-basic-setup")
                click("#studio-connection-guide-close")
                mark("separate owner setup guide, no provider traffic")
                # A quoted exact known identifier and reviewed interval are
                # required; a request naming multiple calendars cannot run.
                turn(workflow.EXACT + " and Google Calendar", js, click)
                until(
                    lambda: js(
                        "!document.getElementById('send').disabled&&document.getElementById('thread').querySelectorAll('.entry').length>=2"
                    )
                )
                assert test.action_count() == 0 and not http.calls and f.pilot.reasoner.calls == 0
                selector = 'button[data-target-namespace="outlook-calendar-read"]'
                until(
                    lambda: js(
                        f"!!document.querySelector({json.dumps(selector)})&&!document.querySelector({json.dumps(selector)}).disabled"
                    )
                )
                click(selector)
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-targets').hidden&&document.querySelectorAll('#studio-read-target-list button').length===1"
                    )
                )
                assert js(
                    f"!document.getElementById('studio-read-targets').textContent.includes({json.dumps(fixture.CALENDAR)})"
                )
                screenshot("outlook-calendar-masked-selector")
                click("#studio-read-target-list button")
                assert js(
                    f"document.getElementById('text').value==={json.dumps(workflow.META)}&&document.activeElement.id==='text'&&document.getElementById('studio-read-targets').hidden"
                )
                assert test.action_count() == 0 and f.pilot.reasoner.calls == 0 and not http.calls
                mark("masked admitted calendar metadata selector, compound refused")
                # Deliberately edit rather than infer the event window. Actual
                # owner must provide exact offset and both timestamps.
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
                ready_ms = (time.perf_counter() - start) * 1000
                timing = js("window.fixtureReplyTimings.at(-1)")
                assert (
                    timing["planning_path"] == "outlook-calendar-exact-owner-read-review"
                    and timing["model_ms"] == 0
                    and f.pilot.reasoner.calls == 0
                )
                payload = js(
                    "Object.fromEntries(Array.from(document.querySelectorAll('.action-payload > div'),e=>[e.querySelector('dt').textContent,e.querySelector('dd').textContent]))"
                )
                assert payload == {
                    "calendar id": fixture.CALENDAR,
                    "start at": fixture.START,
                    "end at": fixture.END,
                    "max results": "2",
                }, payload
                assert js(
                    "[...document.querySelectorAll('#studio-action-region .action-payload dt')].map(x=>x.textContent)"
                ) == ["calendar id", "start at", "end at", "max results"]
                assert not http.calls
                action = js(
                    "document.getElementById('studio-action-region').innerText.match(/Action ID: ([a-f0-9]{32})/)[1]"
                )
                screenshot("outlook-calendar-exact-offset-review")
                click(".action-controls button.primary")
                until(
                    lambda: js(
                        "document.querySelector('.action-result h4')?.textContent==='Verified receipt'"
                    ),
                    seconds=25,
                )
                assert js(
                    "document.querySelector('#studio-action-region section.action-result').textContent.includes('does not establish availability')&&document.querySelector('#studio-action-region section.action-result').textContent.includes('reported another page')"
                )
                assert js(
                    f"(()=>{{const receipt=document.querySelector('#studio-action-region section.action-result'),thread=document.getElementById('thread');return {json.dumps(retrieved)}.every(x=>!receipt.textContent.includes(x)&&!thread.textContent.includes(x))}})()"
                ) and absent(js, private_literals)
                paths = [
                    fixture.ME_PATH,
                    fixture.ORG_PATH,
                    fixture.CALENDAR_PATH,
                    fixture.PAGE_PATH,
                    fixture.CALENDAR_PATH,
                    fixture.ME_PATH,
                    fixture.ORG_PATH,
                ]
                assert [row["path"] for row in http.calls] == paths
                data = f.store.task(action)["result"]["data"]
                assert (
                    data["event_count"] == 2
                    and not data["complete"]
                    and data["events"][1]["subject"] is None
                    and data["coverage"]["continuation_reported"]
                )
                for literal in private_literals:
                    assert literal not in json.dumps(data)
                mark(
                    "exact offset review, no model, seven fixture GETs only after approval, counts-only no availability",
                    review_ready_ms=round(ready_ms, 3),
                    exact_model_calls=0,
                    provider_fixture_gets=7,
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
                    f"(()=>{{const p=document.querySelector('#studio-tasks .source-preview');return p.textContent.includes({json.dumps(fixture.NORMAL)})&&p.textContent.includes('08:00:00.1234567 UTC')&&p.textContent.includes('Subject withheld')&&p.textContent.includes('not a verified schedule or availability calculation')&&!p.querySelector('img,script,button,a')}})()"
                )
                assert absent(js, private_literals) and fixture.NORMAL not in json.dumps(
                    f.store.history(f.account, for_reasoning=True)
                )
                js("document.querySelector('#studio-tasks .source-preview').scrollIntoView({block:'center'})")
                screenshot("outlook-calendar-partial-redacted-activity")
                mark("literal inert authenticated UTC Activity, redaction and no continuation token")
                turn("Company on habitat", js, click)
                until(lambda: hidden(js))
                assert absent(js, retrieved + private_literals)
                turn("Company off", js, click)
                until(lambda: saved(js))
                leave(js, click)
                mark("Company context isolation")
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
                    assert hidden(js) and absent(js, retrieved + private_literals)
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
                click('#studio-read-connection-list button[data-namespace="outlook-calendar-read"]')
                until(lambda: js("!document.getElementById('studio-read-connection-confirm').disabled"))
                click("#studio-read-connection-confirm")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
                assert absent(js, retrieved + private_literals)
            assert (
                test.manager.load(f.account) is None
                and f.store.task(action)["result"] is None
                and test.peer.manager.load(f.account) == peer
            )
            with room(f.pilot) as lab:
                connect(lab, rpc, js, click)
                until(lambda: saved(js, "Not connected"))
                assert absent(js, retrieved + private_literals)
                screenshot("outlook-calendar-revoked-preserving-slides")
                leave(js, click)
            assert len(http.calls) == 7
            mark("offline no model/provider, exact local revoke preserves Slides")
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
            owned_closure=owned["after"]["active"],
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

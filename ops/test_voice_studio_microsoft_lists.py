"""Actual authenticated disposable Chromium Microsoft Lists transient metadata only."""

import argparse
import json
from pathlib import Path
import time
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_microsoft_lists_workflow as workflow
import test_pilot_microsoft_lists_provider as fixture


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "stages": [],
        "evidence": "actual owner-local Chromium + synthetic exact Microsoft Lists selected metadata GETs, no live provider",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = workflow.MicrosoftListsWorkflowTests()
    case.setUp()
    f = case.f
    private = [
        fixture.PRIVATE,
        fixture.ITEM_TITLE,
        fixture.TOKEN,
        fixture.SUBJECT,
        fixture.TENANT,
        fixture.SITE,
        fixture.COLLECTION,
        fixture.WEB,
        fixture.CLIENT,
        fixture.APP,
        fixture.UNIQUE,
        fixture.SITE_URL,
        fixture.CREATED,
        fixture.MODIFIED,
    ]
    try:
        f.now = time.time()
        case.peer.manager.publish(
            f.account,
            expected_revision=case.peer.manager.revision(f.account),
            expected_epoch=case.peer.epoch(),
            credentials=case.peer.credentials(),
        )
        case.manager.publish(
            f.account,
            expected_revision=case.manager.revision(f.account),
            expected_epoch=case.epoch(),
            credentials=case.credentials(),
        )
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        peer = case.peer.manager.load(f.account)
        with (
            case.server(fixture.sequence() + fixture.sequence(True)) as http,
            browser(chrome, output, profile_prefix="vance-microsoft-lists-transient-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):

            def connect(lab):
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
                window.fixtureTransientFrames=[];window.fixtureStatusFrames=[];window.fixtureTimings=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type==='studio-transient-read')fixtureTransientFrames.push(v);if(v.type==='local-review-result')fixtureStatusFrames.push(v);if(v.type==='reply'&&v.timing)fixtureTimings.push(v.timing);}catch{}});""")
                until(
                    lambda: js(
                        "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                    ),
                    seconds=20,
                )

            def saved():
                return js(
                    "document.querySelector('[data-connection-id=microsoft-lists-read]')?.textContent.includes('Saved authorization')"
                )

            def turn(text):
                until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
                js(
                    f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")

            def absent(selector):
                return js(
                    f"{json.dumps(private)}.every(x=>!document.querySelector({json.dumps(selector)})?.textContent.includes(x))"
                )

            def hidden():
                return js(
                    "document.getElementById('studio-transient-read').hidden&&!document.getElementById('studio-transient-content').children.length"
                )

            def leave():
                if js("document.getElementById('studio-header-state').textContent!=='Session ended'"):
                    click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )

            with room(f.pilot) as lab:
                connect(lab)
                click('[data-workspace-destination="connections"]')
                js("document.getElementById('studio-read-connections').open=true")
                until(saved, seconds=20)
                guide = 'button[data-setup-guide="microsoft-lists"]'
                until(
                    lambda: js(
                        f"!!document.querySelector({json.dumps(guide)})&&!document.querySelector({json.dumps(guide)}).disabled"
                    )
                )
                click(guide)
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                assert js(
                    "(()=>{const body=document.getElementById('studio-connection-guide-body');return body.textContent.includes('Sites.Read.All')&&body.textContent.includes('saved metadata or item Title')&&body.textContent.includes('docs/microsoft-lists-exact-item-title.md')&&!body.querySelector('pre')})()"
                )
                click("#studio-connection-guide-close")
                mark("read-only-setup-requirements-guide-no-http")
                selector = 'button[data-target-namespace="microsoft-lists-read"]'
                until(
                    lambda: js(
                        f"!!document.querySelector({json.dumps(selector)})&&!document.querySelector({json.dumps(selector)}).disabled"
                    )
                )
                click(selector)
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-targets').hidden&&document.querySelectorAll('#studio-read-target-list button').length===2"
                    )
                )
                assert js(
                    f"!document.getElementById('studio-read-targets').textContent.includes({json.dumps(fixture.LIST)})&&document.getElementById('studio-read-targets').textContent.includes('Prepare list metadata')"
                )
                click("#studio-read-target-list .read-target-row button")
                assert js(f"document.getElementById('text').value==={json.dumps(workflow.EXACT)}")
                assert not http.calls and f.pilot.reasoner.calls == 0
                mark("exact-masked-chooser-no-http")
                click("#send")
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    ),
                    seconds=20,
                )
                assert not http.calls
                timing = js("fixtureTimings.at(-1)")
                assert (
                    timing["planning_path"] == "microsoft-lists-exact-owner-read-review"
                    and timing["model_ms"] == 0
                )
                click(".action-controls button.primary")
                try:
                    until(lambda: js("!document.getElementById('studio-transient-read').hidden"), seconds=55)
                except TimeoutError:
                    mark(
                        "temporary-panel-timeout",
                        fixture_calls=len(http.calls),
                        status=js(
                            "fixtureStatusFrames.map(x=>({status:x.status,state:x.activity?.state,result:x.activity?.result?.operation}))"
                        ),
                        transient_frames=js("fixtureTransientFrames.length"),
                    )
                    raise
                fixture.check_calls(http.calls, False)
                frame = js("fixtureTransientFrames.at(-1)")
                assert (
                    frame["projection"]["list"]
                    == {
                        "title": fixture.PRIVATE,
                        "created_at": fixture.CREATED,
                        "modified_at": fixture.MODIFIED,
                    }
                    and frame["projection"]["item"] is None
                )
                status = js("fixtureStatusFrames.filter(x=>x.status==='verified').at(-1)")
                assert (
                    status["activity"]["receipt"] is None
                    and status["activity"]["result"]["provider_metadata_persisted"] is False
                )
                assert all(v not in json.dumps(status) for v in private)
                assert absent("#thread") and absent("#studio-action-region") and absent("#studio-tasks")
                assert js(
                    f"(()=>{{const t=document.getElementById('studio-transient-content');return t.textContent.includes({json.dumps(fixture.PRIVATE)})&&t.textContent.includes('List created UTC')&&t.textContent.includes('List modified UTC')&&t.textContent.includes('No other item fields')&&!t.querySelector('img,a,script,input,button,pre')}})()"
                )
                assert js(
                    f"{json.dumps(private)}.every(x=>!JSON.stringify(localStorage).includes(x)&&!JSON.stringify(sessionStorage).includes(x))"
                )
                case.no_private_persistence()
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                screenshot("microsoft-lists-temporary-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                screenshot("microsoft-lists-temporary-mobile")
                assert js("document.documentElement.scrollWidth<=innerWidth+2")
                mark("exact-reviewed-six-selected-get-transient-literal-desktop-mobile")
                click("#studio-transient-close")
                until(hidden)
                assert len(http.calls) == 6
                click('[data-workspace-destination="connections"]')
                js("document.getElementById('studio-read-connections').open=true")
                until(
                    lambda: js(
                        f"!!document.querySelector({json.dumps(selector)})&&!document.querySelector({json.dumps(selector)}).disabled"
                    )
                )
                click(selector)
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-targets').hidden&&document.querySelectorAll('#studio-read-target-list button').length===2"
                    )
                )
                click("#studio-read-target-list .read-target-row button:nth-of-type(2)")
                assert js(f"document.getElementById('text').value==={json.dumps(fixture.ITEM_EXACT)}")
                assert len(http.calls) == 6
                click("#send")
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    ),
                    seconds=20,
                )
                assert len(http.calls) == 6
                click(".action-controls button.primary")
                until(lambda: js("!document.getElementById('studio-transient-read').hidden"), seconds=55)
                fixture.check_calls(http.calls[6:], True)
                frame = js("fixtureTransientFrames.at(-1)")
                assert frame["projection"]["item"] == {
                    "title": fixture.ITEM_TITLE,
                    "created_at": fixture.CREATED,
                    "modified_at": fixture.MODIFIED,
                }
                assert js(
                    f"document.getElementById('studio-transient-content').textContent.includes({json.dumps(fixture.ITEM_TITLE)})&&document.getElementById('studio-transient-content').textContent.includes('Selected item Title only')"
                )
                assert absent("#thread") and absent("#studio-action-region") and absent("#studio-tasks")
                case.no_private_persistence()
                screenshot("microsoft-lists-item-mobile")
                mark("separate-eight-read-saved-item-title-only")
                click("#studio-transient-close")
                until(hidden)
                leave()
                mark("closed-transient-and-session")
        case.no_private_persistence()
        assert case.peer.manager.load(f.account) == peer and f.pilot.reasoner.calls == 0
        markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
        assert (
            len(markers) == 1
            and markers[0]["verified_closed"] is True
            and markers[0]["body_state"] == "completed"
        )
        mark(
            "closed",
            complete=True,
            fixture_http_reads=14,
            model_calls=0,
            provider_literal_in_sql=False,
            owner_browser_closed=True,
        )
        return report
    finally:
        case.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

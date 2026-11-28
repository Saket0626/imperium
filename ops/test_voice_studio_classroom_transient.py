"""Actual authenticated Chromium temporary Classroom view; synthetic GETs only."""

import argparse
import json
from pathlib import Path
import threading
import time

from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_classroom_transient_workflow as workflow
import test_pilot_google_classroom_provider as fixture


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "evidence": "actual owner-local Chromium and synthetic checked HTTP, no real provider",
        "stages": [],
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = workflow.ClassroomTransientWorkflowTests()
    case.setUp()
    f = case.f
    host_exceptions = []
    previous_trace = threading.gettrace()

    def trace_handler(frame, event, arg):
        if event == "exception":
            kind = arg[0].__name__
            if kind not in {"TimeoutError", "StopIteration"}:
                # Synthetic fixture only. Record a source line and exception
                # class, never exception values or any wire payload.
                host_exceptions.append({"line": frame.f_lineno, "type": kind})
        return trace_handler

    def trace_thread(frame, event, arg):
        if (
            event == "call"
            and frame.f_code.co_name == "handle"
            and frame.f_code.co_filename.endswith("local_voice.py")
        ):
            return trace_handler
        return None

    threading.settrace(trace_thread)
    try:
        f.now = time.time()
        for connection in (case.peer, case):
            connection.manager.publish(
                f.account,
                expected_revision=connection.manager.revision(f.account),
                expected_epoch=connection.epoch(),
                credentials=connection.credentials(),
            )
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        peer = case.peer.manager.load(f.account)
        responses = (
            fixture.page_reads([fixture.work()], continuation=fixture.CONTINUATION)
            + fixture.page_reads([fixture.work()], continuation=fixture.CONTINUATION)
            + fixture.meta_reads()
        )
        private = [
            fixture.PRIVATE_COURSE,
            fixture.PRIVATE_TITLE,
            fixture.WORK,
            fixture.OTHER,
            fixture.TOKEN,
            fixture.CONTINUATION,
            fixture.MEMBERSHIP_CONTINUATION,
        ]

        with (
            case.server(responses) as http,
            browser(chrome, output, profile_prefix="vance-classroom-transient-chrome-") as (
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
                window.fixtureTransientFrames=[];window.fixtureStatusFrames=[];window.fixtureTimings=[];window.fixtureControlFrames=[];window.fixtureSent=[];window.fixtureClose=null;ws.addEventListener('close',e=>{fixtureClose={code:e.code,clean:e.wasClean};});const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);fixtureSent.push({type:v.type,generation:v.generation,scope:v.scope,keys:Object.keys(v).sort(),mode:v.mode});}catch{}return original.call(this,data);};ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type==='studio-transient-read')fixtureTransientFrames.push(v);if(v.type==='local-review-result')fixtureStatusFrames.push(v);if(v.type==='reply'&&v.timing)fixtureTimings.push(v.timing);if(['turn','reply','context-changed','studio-state'].includes(v.type))fixtureControlFrames.push({type:v.type,generation:v.generation,scope:v.company?.scope??v.studio?.scope,active:v.company?.active,visibility:v.studio?.connection_directory?.visibility});}catch{}});""")
                until(
                    lambda: js(
                        "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                    ),
                    seconds=20,
                )

            def saved():
                return js("document.getElementById('studio-classroom')?.textContent==='Saved authorization'")

            def turn(text):
                until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
                js(
                    f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")

            def no_literal(selector):
                return js(
                    f"{json.dumps(private)}.every(x=>!document.querySelector({json.dumps(selector)})?.textContent.includes(x))"
                )

            def hidden():
                return js(
                    "document.getElementById('studio-transient-read').hidden&&!document.getElementById('studio-transient-content').children.length"
                )

            def approve(text, expected_total, *, already_composed=False):
                prior = len(http.calls)
                if already_composed:
                    click("#send")
                else:
                    turn(text)
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    ),
                    seconds=20,
                )
                assert len(http.calls) == prior and f.pilot.reasoner.calls == 0
                timing = js("fixtureTimings.at(-1)")
                assert (
                    timing["planning_path"] == "classroom-exact-owner-read-review" and timing["model_ms"] == 0
                )
                click(".action-controls button.primary")
                until(lambda: js("!document.getElementById('studio-transient-read').hidden"), seconds=20)
                assert len(http.calls) == expected_total
                generic = js("fixtureStatusFrames.filter(x=>x.status==='verified').at(-1)")
                assert (
                    generic["activity"]["receipt"] is None
                    and generic["activity"]["result"]["provider_metadata_persisted"] is False
                )
                assert all(value not in json.dumps(generic) for value in private)
                assert (
                    no_literal("#thread")
                    and no_literal("#studio-action-region")
                    and no_literal("#studio-tasks")
                )
                assert js(
                    "!document.getElementById('studio-transient-content').querySelector('img,a,script,input,button,pre')"
                )
                assert js(
                    f"{json.dumps(private)}.every(x=>!JSON.stringify(localStorage).includes(x)&&!JSON.stringify(sessionStorage).includes(x))"
                )
                case.assert_no_source_persistence()
                return generic["action_id"]

            with room(f.pilot) as lab:
                connect(lab)
                until(saved, seconds=20)
                click('[data-workspace-destination="connections"]')
                js("document.getElementById('studio-read-connections').open=true")
                until(
                    lambda: js(
                        "!!document.querySelector('button[data-setup-guide=google-classroom]')&&!document.querySelector('button[data-setup-guide=google-classroom]').disabled"
                    )
                )
                click("button[data-setup-guide=google-classroom]")
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                assert js(
                    "document.getElementById('studio-connection-guide-body').textContent.includes('There is no runnable live setup command')&&!document.getElementById('studio-connection-guide-body').querySelector('pre')"
                )
                click("#studio-connection-guide-close")
                selector = 'button[data-target-namespace="google-classroom-read"]'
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
                    f"!document.getElementById('studio-read-targets').textContent.includes({json.dumps(fixture.COURSE)})"
                )
                click("#studio-read-target-list button:nth-of-type(2)")
                command = workflow.EXACT.replace("limit 2", "limit 10")
                assert js(
                    f"document.getElementById('text').value==={json.dumps(command)}&&document.activeElement.id==='text'"
                )
                assert not http.calls and f.pilot.reasoner.calls == 0
                mark("restricted-guide-and-editable-masked-chooser", no_automatic_dispatch=True)

                approve(command, 7, already_composed=True)
                assert js(
                    f"document.getElementById('studio-transient-content').textContent.includes({json.dumps(fixture.PRIVATE_TITLE)})&&document.getElementById('studio-transient-content').textContent.includes('Another page reported')"
                )
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                screenshot("classroom-temporary-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("classroom-temporary-mobile")
                # Fixture-only capture permits injection of a deliberately late
                # duplicate. The live production renderer does not keep frames.
                old = js("fixtureTransientFrames.at(-1)")
                click("#studio-transient-close")
                until(hidden)
                js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                assert hidden()
                assert js(
                    "document.getElementById('studio-action-region').textContent.includes('Returned metadata is not retained')"
                )
                click("#studio-action-region .action-controls button:last-child")
                until(lambda: js("fixtureStatusFrames.filter(x=>x.status==='verified').length>=2"))
                assert hidden() and len(http.calls) == 7
                click('[data-workspace-destination="activity"]')
                until(lambda: js("!!document.querySelector('#studio-tasks .task-detail-toggle')"))
                click("#studio-tasks .task-detail-toggle")
                until(
                    lambda: js(
                        "document.getElementById('studio-tasks').textContent.includes('Returned metadata was not retained')"
                    )
                )
                assert no_literal("#studio-tasks") and hidden()
                js("fixtureTransientFrames.length=0")
                mark("one-use-inert-view-and-generic-only-status", desktop_and_mobile=True, no_replay=True)
                # The mobile rendering was already exercised above. Return
                # to the ordinary viewport for the independent scope/revoke
                # workflow to avoid an unrelated sticky-rail click target.
                rpc("Emulation.clearDeviceMetricsOverride")

                approve(workflow.EXACT, 14)
                old = js("fixtureTransientFrames.at(-1)")
                turn("Company on habitat")
                until(lambda: hidden() and js("!document.getElementById('studio-classroom')"))
                js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                assert hidden() and no_literal("body")
                turn("Company off")
                try:
                    until(saved, seconds=20)
                except TimeoutError:
                    diagnostic = js(
                        "({status:document.getElementById('status').textContent,header:document.getElementById('studio-header-state').textContent,send_disabled:document.getElementById('send').disabled,stage:document.body.dataset.stage,companyScope,studioCompanyActive,frames:fixtureControlFrames.slice(-12),sent:fixtureSent.slice(-24),close:fixtureClose,badge:document.getElementById('studio-classroom')?.textContent})"
                    )
                    diagnostic["host_exceptions"] = host_exceptions[-20:]
                    diagnostic["host_cleanup"] = lab.cleanup_stats
                    with f.store.read_db() as db:
                        state = db.execute(
                            "SELECT generation,enabled,muted FROM company_state WHERE account_id=?",
                            (f.account,),
                        ).fetchone()
                        diagnostic["host_company"] = dict(state) if state else None
                        diagnostic["account_epoch"] = db.execute(
                            "SELECT epoch FROM accounts WHERE id=?", (f.account,)
                        ).fetchone()[0]
                    diagnostic["session_epoch"] = getattr(lab.session, "epoch", None)
                    (output / "scope-return-failure.json").write_text(
                        json.dumps(diagnostic, indent=2), encoding="utf8"
                    )
                    screenshot("scope-return-failure")
                    raise
                js("fixtureTransientFrames.length=0")
                mark("private-turn-retires-literal-and-refuses-late-frame")

                approve(workflow.META, 19)
                assert js(
                    f"document.getElementById('studio-transient-content').textContent.includes({json.dumps(fixture.PRIVATE_COURSE)})&&!document.getElementById('studio-transient-content').textContent.includes({json.dumps(fixture.PRIVATE_TITLE)})"
                )
                assert case.revoke()
                until(hidden, seconds=15)
                assert no_literal("body")
                if js("document.getElementById('studio-header-state').textContent!=='Session ended'"):
                    click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
                mark("out-of-band-revoke-retires-active-view")

            with room(f.pilot) as lab:
                connect(lab)
                until(
                    lambda: js(
                        "document.getElementById('studio-classroom')?.textContent==='Not connected'&&document.getElementById('studio-google-tasks')?.textContent==='Saved authorization'"
                    ),
                    seconds=20,
                )
                assert hidden() and no_literal("body")
                click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
                mark("rejoin-has-no-result-and-preserves-peer")

        case.assert_no_source_persistence()
        assert case.peer.manager.load(f.account) == peer and f.pilot.reasoner.calls == 0
        markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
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
            fixture_gets=19,
            model_calls=0,
            provider_literal_in_sql=False,
            owner_browser_closed=True,
        )
        return report
    finally:
        threading.settrace(previous_trace)
        case.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

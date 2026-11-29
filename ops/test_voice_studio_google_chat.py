"""Actual authenticated disposable Chromium Google Chat transient metadata only."""

import argparse
import json
from pathlib import Path
import time
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_google_chat_workflow as workflow
import test_pilot_google_chat_provider as fixture


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "stages": [],
        "evidence": "actual owner-local Chromium + synthetic exact Google Chat GET, no live provider",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = workflow.GoogleChatWorkflowTests()
    case.setUp()
    f = case.f
    private = [
        fixture.PRIVATE_TITLE,
        fixture.CREATED,
        fixture.TOKEN,
        fixture.SUBJECT,
        fixture.PRIVATE_DOMAIN,
    ]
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
        unknown = fixture.space()
        unknown.pop("createTime")
        responses = fixture.reads() + fixture.reads(unknown) + fixture.reads()
        with (
            case.server(responses) as http,
            browser(chrome, output, profile_prefix="vance-google-chat-transient-chrome-") as (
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
                    "document.getElementById('studio-google-chat')?.textContent==='Saved authorization'"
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

            def approve(expected_total):
                prior = len(http.calls)
                turn(workflow.EXACT)
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    ),
                    seconds=20,
                )
                assert len(http.calls) == prior and f.pilot.reasoner.calls == 0
                timing = js("fixtureTimings.at(-1)")
                assert timing["planning_path"] == "chat-exact-owner-read-review" and timing["model_ms"] == 0
                started = time.monotonic()
                click(".action-controls button.primary")
                try:
                    # Provider read itself is bounded at 30s. A terminal host
                    # status or missing view must still leave exact diagnostics.
                    until(
                        lambda: js("!document.getElementById('studio-transient-read').hidden"),
                        seconds=40,
                    )
                except TimeoutError:
                    statuses = js(
                        "fixtureStatusFrames.map(x=>({status:x.status,verified:x.activity?.verified,resultKeys:Object.keys(x.activity?.result||{}),state:x.activity?.state}))"
                    )
                    frames = js(
                        "fixtureTransientFrames.map(x=>({type:x.type,operation:x.operation,keys:Object.keys(x.projection||{}),spaceKeys:Object.keys(x.projection?.space||{}),ttl:x.ttl_ms}))"
                    )
                    with f.store.read_db() as db:
                        states = [
                            dict(row)
                            for row in db.execute(
                                "SELECT state FROM tasks WHERE kind='action' ORDER BY created"
                            )
                        ]
                    diagnostic = {
                        "elapsed_seconds": time.monotonic() - started,
                        "fixture_http_reads": len(http.calls),
                        "expected_reads": expected_total,
                        "paths": [
                            "identity"
                            if call["path"] == fixture.IDENTITY_PATH
                            else "metadata"
                            if call["path"] == fixture.SPACE_PATH
                            else "unexpected"
                            for call in http.calls
                        ],
                        "status_frames": statuses,
                        "transient_frames": frames,
                        "action_states": states,
                        "panel_hidden": js("document.getElementById('studio-transient-read').hidden"),
                    }
                    (output / "transient-timeout.json").write_text(
                        json.dumps(diagnostic, indent=2), encoding="utf8"
                    )
                    screenshot("transient-timeout")
                    raise
                assert len(http.calls) == expected_total
                batch = http.calls[prior:expected_total]
                assert [call["path"] for call in batch] == [
                    fixture.IDENTITY_PATH,
                    fixture.SPACE_PATH,
                    fixture.SPACE_PATH,
                    fixture.IDENTITY_PATH,
                ]
                for call in batch:
                    assert (
                        call["method"] == "GET"
                        and call["authorization"] == "Bearer " + fixture.TOKEN
                        and call["encoding"] == "identity"
                        and call["cookie"] is None
                    )
                    assert call["params"] == (
                        {} if call["path"] == fixture.IDENTITY_PATH else {"fields": [fixture.p.SPACE_FIELDS]}
                    )
                status = js("fixtureStatusFrames.filter(x=>x.status==='verified').at(-1)")
                assert status["activity"]["receipt"] is None and set(status["activity"]["result"]) == {
                    "provider",
                    "operation",
                    "verified",
                    "retrieved_at",
                    "provider_metadata_persisted",
                }
                assert (
                    status["activity"]["result"]["provider"] == fixture.p.PROVIDER
                    and status["activity"]["result"]["operation"] == fixture.p.SPACE_GET
                    and status["activity"]["result"]["verified"] is True
                    and status["activity"]["result"]["provider_metadata_persisted"] is False
                )
                assert all(value not in json.dumps(status) for value in private)
                frame = js("fixtureTransientFrames.at(-1)")
                projection = frame["projection"]
                assert (
                    set(projection)
                    == {
                        "metadata_retention",
                        "space",
                        "ownership_verified",
                        "user_membership_verified",
                        "recipient_authorized",
                        "auto_import",
                    }
                    and projection["metadata_retention"] == "transient-only"
                    and projection["ownership_verified"] is False
                    and projection["user_membership_verified"] is False
                    and projection["recipient_authorized"] is False
                    and projection["auto_import"] is False
                )
                assert set(projection["space"]) == {"display_name", "space_type", "created_at"}
                assert all(
                    value not in json.dumps(projection)
                    for value in (
                        fixture.SPACE,
                        fixture.TOKEN,
                        fixture.SUBJECT,
                        fixture.PRIVATE_DOMAIN,
                    )
                )
                assert absent("#thread") and absent("#studio-action-region") and absent("#studio-tasks")
                assert js(
                    "document.getElementById('studio-transient-title').textContent==='Google Chat'&&!document.getElementById('studio-transient-content').querySelector('img,a,script,input,button,pre')"
                )
                assert js(
                    f"{json.dumps(private)}.every(x=>!JSON.stringify(localStorage).includes(x)&&!JSON.stringify(sessionStorage).includes(x))"
                )
                case.assert_no_source_persistence()
                return projection

            with room(f.pilot) as lab:
                connect(lab)
                until(saved, seconds=20)
                click('[data-workspace-destination="connections"]')
                js("document.getElementById('studio-read-connections').open=true")
                guide = 'button[data-setup-guide="google-chat"]'
                until(
                    lambda: js(
                        f"!!document.querySelector({json.dumps(guide)})&&!document.querySelector({json.dumps(guide)}).disabled"
                    )
                )
                click(guide)
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                assert js(
                    "document.getElementById('studio-connection-guide-body').textContent.includes('There is no runnable live setup command')&&document.querySelector('[data-connection-id=google-chat-read] .connection-dependency').textContent.includes('Live setup unavailable')&&!document.getElementById('studio-connection-guide-body').querySelector('pre')"
                )
                click("#studio-connection-guide-close")
                selector = 'button[data-target-namespace="google-chat-read"]'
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
                    f"!document.getElementById('studio-read-targets').textContent.includes({json.dumps(fixture.SPACE)})&&document.getElementById('studio-read-targets').textContent.includes('Prepare space metadata')"
                )
                click("#studio-read-target-list .read-target-row button")
                assert js(
                    f"document.getElementById('text').value==={json.dumps(workflow.EXACT)}&&document.activeElement.id==='text'"
                )
                assert not http.calls and f.pilot.reasoner.calls == 0
                mark("independent-guide-and-masked-exact-space-chooser", no_automatic_dispatch=True)
                projection = approve(4)
                assert projection["space"] == {
                    "display_name": fixture.PRIVATE_TITLE,
                    "space_type": "SPACE",
                    "created_at": fixture.CREATED,
                }
                assert js(
                    f"(()=>{{const t=document.getElementById('studio-transient-content').textContent;return t.includes({json.dumps(fixture.PRIVATE_TITLE)})&&t.includes('Space name')&&t.includes('Space type: Named space')&&t.includes('Space access is not proof of ownership or user membership.')}})()"
                )
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                screenshot("google-chat-temporary-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("google-chat-temporary-mobile")
                old = js("fixtureTransientFrames.at(-1)")
                click("#studio-transient-close")
                until(hidden)
                js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                assert hidden()
                click("#studio-action-region .action-controls button:last-child")
                until(lambda: js("fixtureStatusFrames.filter(x=>x.status==='verified').length>=2"))
                assert hidden() and len(http.calls) == 4
                click('[data-workspace-destination="activity"]')
                until(lambda: js("!!document.querySelector('#studio-tasks .task-detail-toggle')"))
                click("#studio-tasks .task-detail-toggle")
                until(
                    lambda: js(
                        "document.getElementById('studio-tasks').textContent.includes('Returned metadata was not retained')"
                    )
                )
                assert absent("#studio-tasks")
                js("fixtureTransientFrames.length=0")
                mark("one-use-literal-space-view-and-generic-status", mobile_no_overflow=True, no_replay=True)
                rpc("Emulation.clearDeviceMetricsOverride")
                projection = approve(8)
                assert projection["space"]["created_at"] is None
                assert projection["space"]["display_name"] == fixture.PRIVATE_TITLE
                assert js(
                    "document.getElementById('studio-transient-content').textContent.includes('Created: Not reported')"
                )
                screenshot("google-chat-unknown-metadata")
                old = js("fixtureTransientFrames.at(-1)")
                turn("Company on habitat")
                until(lambda: hidden() and js("!document.getElementById('studio-google-chat')"), seconds=20)
                js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                assert hidden() and absent("body")
                leave()
                mark("unknown-metadata-and-private-turn-retirement")
            with room(f.pilot) as lab:
                connect(lab)
                assert hidden() and absent("body")
                turn("Company off")
                until(saved, seconds=20)
                projection = approve(12)
                assert projection["space"]["display_name"] == fixture.PRIVATE_TITLE
                assert case.revoke()
                until(hidden, seconds=15)
                assert absent("body")
                leave()
                mark("normal-rejoin-fresh-read-and-revocation")
            with room(f.pilot) as lab:
                connect(lab)
                until(
                    lambda: js(
                        "document.getElementById('studio-google-chat')?.textContent==='Not connected'&&document.getElementById('studio-google-tasks')?.textContent==='Saved authorization'"
                    ),
                    seconds=20,
                )
                assert hidden() and absent("body")
                leave()
                mark("revoked-rejoin-no-view-peer-preserved")
            offline = workflow.build_owner_pilot(
                {"state_directory": str(f.path)},
                f.store,
                workflow.NoReadyModel(),
                f.account,
                offline=True,
                allow_local_only=True,
            )
            try:
                with room(offline) as lab:
                    connect(lab)
                    until(
                        lambda: js(
                            "document.getElementById('studio-account-note').textContent.includes('offline')"
                        )
                    )
                    assert (
                        hidden()
                        and absent("body")
                        and js(
                            "!document.getElementById('studio-google-chat')&&document.getElementById('studio-read-connections').hidden"
                        )
                    )
                    turn(workflow.EXACT)
                    until(
                        lambda: js("document.getElementById('thread').textContent.includes('connected apps')")
                    )
                    assert hidden() and len(http.calls) == 12 and offline.reasoner.calls == 0
                    leave()
                    mark("offline-no-provider-view-or-read")
            finally:
                offline.close()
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
            fixture_http_reads=12,
            identity_gets=6,
            space_metadata_gets=6,
            nullable_not_inferred=True,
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

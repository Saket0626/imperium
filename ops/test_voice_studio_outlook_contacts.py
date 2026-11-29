"""Actual authenticated disposable Chromium Outlook Contacts transient metadata only."""

import argparse
import json
from pathlib import Path
import time
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_outlook_contacts_workflow as workflow
import test_pilot_outlook_contacts_provider as fixture


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "stages": [],
        "evidence": "actual owner-local Chromium + synthetic exact Outlook Contacts GET, no live provider",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = workflow.OutlookContactsWorkflowTests()
    case.setUp()
    f = case.f
    private = [
        fixture.NAME,
        fixture.COMPANY,
        fixture.TOKEN,
        fixture.SUBJECT,
        fixture.TENANT,
        fixture.REQUEST_ID,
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
        responses = (
            fixture.reads()
            + fixture.identity()
            + [fixture.result({"id": fixture.CONTACT})]
            + fixture.identity()
            + fixture.reads()
        )
        with (
            case.server(responses) as http,
            browser(chrome, output, profile_prefix="vance-outlook-contacts-transient-chrome-") as (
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
                    "document.getElementById('studio-outlook-contacts')?.textContent==='Saved authorization'"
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
                assert (
                    timing["planning_path"] == "outlook-contacts-exact-owner-read-review"
                    and timing["model_ms"] == 0
                )
                click(".action-controls button.primary")
                until(lambda: js("!document.getElementById('studio-transient-read').hidden"), seconds=20)
                assert len(http.calls) == expected_total
                batch = http.calls[prior:expected_total]
                assert [call["path"] for call in batch] == [
                    fixture.ME_PATH,
                    fixture.ORG_PATH,
                    fixture.PATH,
                    fixture.ME_PATH,
                    fixture.ORG_PATH,
                ]
                for call in batch:
                    assert (
                        call["method"] == "GET"
                        and call["auth"] == "Bearer " + fixture.TOKEN
                        and call["encoding"] == "identity"
                        and call["cookie"] is None
                    )
                    assert call["query"] == {
                        "$select": [fixture.p.CONTACT_FIELDS if call["path"] == fixture.PATH else "id"]
                    }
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
                    and status["activity"]["result"]["operation"] == fixture.p.CONTACT_GET
                    and status["activity"]["result"]["verified"] is True
                    and status["activity"]["result"]["provider_metadata_persisted"] is False
                )
                assert all(value not in json.dumps(status) for value in private)
                frame = js("fixtureTransientFrames.at(-1)")
                projection = frame["projection"]
                assert (
                    set(projection)
                    == {"metadata_retention", "contact", "recipient_authorized", "auto_import"}
                    and projection["metadata_retention"] == "transient-only"
                    and projection["recipient_authorized"] is False
                    and projection["auto_import"] is False
                )
                assert set(projection["contact"]) == {
                    "display_name",
                    "given_name",
                    "surname",
                    "company_name",
                    "job_title",
                }
                assert all(
                    value not in json.dumps(projection)
                    for value in (
                        fixture.CONTACT,
                        fixture.TOKEN,
                        fixture.SUBJECT,
                        fixture.TENANT,
                        fixture.REQUEST_ID,
                    )
                )
                assert absent("#thread") and absent("#studio-action-region") and absent("#studio-tasks")
                assert js(
                    "document.getElementById('studio-transient-title').textContent==='Outlook Contacts'&&!document.getElementById('studio-transient-content').querySelector('img,a,script,input,button,pre')"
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
                guide = 'button[data-setup-guide="outlook-contacts"]'
                until(
                    lambda: js(
                        f"!!document.querySelector({json.dumps(guide)})&&!document.querySelector({json.dumps(guide)}).disabled"
                    )
                )
                click(guide)
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                assert js(
                    "(()=>{const t=document.getElementById('studio-connection-guide-body').textContent;return t.includes('vance-outlook-contacts-setup.ps1')&&t.includes('-ExactContactIds')&&t.includes('Contacts.Read')&&t.includes('User.Read')&&t.includes('http://localhost/vance-outlook-contacts')})()"
                )
                click("#studio-connection-guide-close")
                selector = 'button[data-target-namespace="outlook-contacts-read"]'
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
                    f"!document.getElementById('studio-read-targets').textContent.includes({json.dumps(fixture.CONTACT)})&&document.getElementById('studio-read-targets').textContent.includes('Prepare contact metadata')"
                )
                click("#studio-read-target-list .read-target-row button")
                assert js(
                    f"document.getElementById('text').value==={json.dumps(workflow.EXACT)}&&document.activeElement.id==='text'"
                )
                assert not http.calls and f.pilot.reasoner.calls == 0
                mark("independent-guide-and-masked-exact-contact-chooser", no_automatic_dispatch=True)
                projection = approve(5)
                assert projection["contact"] == {
                    "display_name": fixture.NAME,
                    "given_name": "Mia",
                    "surname": None,
                    "company_name": fixture.COMPANY,
                    "job_title": "",
                }
                assert js(
                    f"(()=>{{const t=document.getElementById('studio-transient-content').textContent;return t.includes({json.dumps(fixture.NAME)})&&t.includes({json.dumps(fixture.COMPANY)})&&t.includes('Surname')&&t.includes('Job title')&&t.includes('Not reported')&&t.includes('(Blank text)')&&t.includes('No recipient was selected or authorized; nothing was imported.') }})()"
                )
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                screenshot("outlook-contacts-temporary-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("outlook-contacts-temporary-mobile")
                old = js("fixtureTransientFrames.at(-1)")
                click("#studio-transient-close")
                until(hidden)
                js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                assert hidden()
                click("#studio-action-region .action-controls button:last-child")
                until(lambda: js("fixtureStatusFrames.filter(x=>x.status==='verified').length>=2"))
                assert hidden() and len(http.calls) == 5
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
                mark(
                    "one-use-literal-contact-view-and-generic-status", mobile_no_overflow=True, no_replay=True
                )
                rpc("Emulation.clearDeviceMetricsOverride")
                projection = approve(10)
                assert all(value is None for value in projection["contact"].values())
                assert absent("#studio-transient-content")
                assert js(
                    "document.getElementById('studio-transient-content').textContent.includes('Not reported')"
                )
                screenshot("outlook-contacts-unknown-metadata")
                old = js("fixtureTransientFrames.at(-1)")
                turn("Company on habitat")
                until(
                    lambda: hidden() and js("!document.getElementById('studio-outlook-contacts')"), seconds=20
                )
                js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                assert hidden() and absent("body")
                leave()
                mark("unknown-metadata-and-private-turn-retirement")
            with room(f.pilot) as lab:
                connect(lab)
                assert hidden() and absent("body")
                turn("Company off")
                until(saved, seconds=20)
                projection = approve(15)
                assert projection["contact"]["display_name"] == fixture.NAME
                assert case.revoke()
                until(hidden, seconds=15)
                assert absent("body")
                leave()
                mark("normal-rejoin-fresh-read-and-revocation")
            with room(f.pilot) as lab:
                connect(lab)
                until(
                    lambda: js(
                        "document.getElementById('studio-outlook-contacts')?.textContent==='Not connected'&&document.getElementById('studio-google-tasks')?.textContent==='Saved authorization'"
                    ),
                    seconds=20,
                )
                assert hidden() and absent("body")
                leave()
                mark("revoked-rejoin-no-view-peer-preserved")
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
            fixture_http_reads=15,
            identity_gets=12,
            contact_metadata_gets=3,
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

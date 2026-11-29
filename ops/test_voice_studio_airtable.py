"""Actual authenticated disposable Chromium Airtable transient metadata only."""

import argparse
import json
from pathlib import Path
import time
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_airtable_workflow as workflow
import test_pilot_airtable_provider as fixture


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "stages": [],
        "evidence": "actual owner-local Chromium + synthetic exact Airtable GET, no live provider",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = workflow.AirtableWorkflowTests()
    case.setUp()
    f = case.f
    private = [fixture.PRIVATE, fixture.TOKEN, fixture.SUBJECT, fixture.CURSOR, fixture.REC]
    try:
        f.now = time.time()
        for connection in (case.peer, case):
            connection.manager.publish(f.account, expected_revision=connection.manager.revision(f.account), expected_epoch=connection.epoch(), credentials=connection.credentials())
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        peer = case.peer.manager.load(f.account)
        with case.server(fixture.reads(fixture.page(offset=fixture.CURSOR))) as http, browser(chrome, output, profile_prefix="vance-airtable-transient-chrome-") as (rpc,js,click,screenshot):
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
                    "document.getElementById('studio-airtable')?.textContent==='Saved authorization'"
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
                until(saved, seconds=20)
                click('[data-workspace-destination="connections"]')
                js("document.getElementById('studio-read-connections').open=true")
                guide='button[data-setup-guide="airtable"]'
                until(lambda: js(f"!!document.querySelector({json.dumps(guide)})&&!document.querySelector({json.dumps(guide)}).disabled"))
                click(guide)
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                assert js("document.getElementById('studio-connection-guide-body').textContent.includes('data.records:read')&&document.getElementById('studio-connection-guide-body').textContent.includes('docs/airtable-portable-read.md')&&!document.querySelector('#studio-connection-guide-body pre')")
                click('#studio-connection-guide-close')
                selector='button[data-target-namespace="airtable-read"]'
                until(lambda: js(f"!!document.querySelector({json.dumps(selector)})&&!document.querySelector({json.dumps(selector)}).disabled"))
                click(selector)
                until(lambda: js("!document.getElementById('studio-read-targets').hidden&&document.querySelectorAll('#studio-read-target-list button').length===1"))
                assert js(f"!document.getElementById('studio-read-targets').textContent.includes({json.dumps(fixture.TABLE)})&&document.getElementById('studio-read-targets').textContent.includes('Prepare 5-record page')")
                click('#studio-read-target-list .read-target-row button')
                assert js(f"document.getElementById('text').value==={json.dumps(workflow.EXACT)}")
                assert not http.calls and f.pilot.reasoner.calls==0
                mark('guide-and-exact-masked-chooser-no-http')
                click('#send')
                until(lambda: js("Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"),seconds=20)
                assert not http.calls
                timing=js('fixtureTimings.at(-1)')
                assert timing['planning_path']=='airtable-exact-owner-read-review' and timing['model_ms']==0
                click('.action-controls button.primary')
                until(lambda: js("!document.getElementById('studio-transient-read').hidden"),seconds=20)
                assert [c['path'] for c in http.calls]==[fixture.IDENTITY_PATH,fixture.PATH,fixture.IDENTITY_PATH]
                assert http.calls[1]['params']=={'fields[]':fixture.FIELDS,'returnFieldsByFieldId':['true'],'pageSize':['5']}
                assert all(c['method']=='GET' and c['authorization']=='Bearer '+fixture.TOKEN and c['cookie'] is None for c in http.calls)
                frame=js('fixtureTransientFrames.at(-1)')
                assert frame['projection']['column_count']==4 and frame['projection']['page']['more_available']
                status=js("fixtureStatusFrames.filter(x=>x.status==='verified').at(-1)")
                assert status['activity']['receipt'] is None and status['activity']['result']['provider_metadata_persisted'] is False
                assert all(v not in json.dumps(status) for v in private)
                assert absent('#thread') and absent('#studio-action-region') and absent('#studio-tasks')
                assert js(f"(()=>{{const t=document.getElementById('studio-transient-content');return t.textContent.includes({json.dumps(fixture.PRIVATE)})&&t.textContent.includes('9007199254740999')&&t.textContent.includes('Not returned')&&t.textContent.includes('False (boolean)')&&!t.querySelector('img,a,script,input,button,pre')}})()")
                assert js(f"{json.dumps(private)}.every(x=>!JSON.stringify(localStorage).includes(x)&&!JSON.stringify(sessionStorage).includes(x))")
                case.assert_no_source_persistence()
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                screenshot('airtable-temporary-desktop')
                rpc('Emulation.setDeviceMetricsOverride',width=390,height=844,deviceScaleFactor=1,mobile=False)
                js("document.getElementById('studio-transient-read').scrollIntoView({block:'center'})")
                screenshot('airtable-temporary-mobile')
                assert js("document.documentElement.scrollWidth<=innerWidth+2")
                mark('exact-reviewed-three-get-transient-literal-desktop-mobile')
                click('#studio-transient-close')
                until(hidden)
                assert len(http.calls)==3
                leave()
                mark('closed-transient-and-session')
        case.assert_no_source_persistence()
        assert case.peer.manager.load(f.account)==peer and f.pilot.reasoner.calls==0
        markers=[json.loads(path.read_text()) for path in output.glob('browser-ownership-*.json')]
        assert len(markers)==1 and markers[0]['verified_closed'] is True and markers[0]['body_state']=='completed'
        mark('closed',complete=True,fixture_http_reads=3,model_calls=0,provider_literal_in_sql=False,owner_browser_closed=True)
        return report
    finally:
        case.doCleanups()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

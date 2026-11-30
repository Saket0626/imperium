"""Actual authenticated offline note/reconnect flow, no external work."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel, OfflineOwnerTests
from test_voice_studio_company_word_game import crew_room
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaHandoff={out:[],inbound:[],ready:[],last:null};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='ready')qaHandoff.ready.push(v.studio?.offline===true);if(v.type==='studio-offline-handoff-result')qaHandoff.inbound.push({request:v.request,status:v.result?.status});});}send(data){if(typeof data==='string'){const v=JSON.parse(data);qaHandoff.out.push(v.type==='studio-offline-handoff'?{type:v.type,operation:v.operation}:{type:v.type});if(v.type==='studio-offline-handoff')qaHandoff.last=data;}return super.send(data);}};})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {"complete": False, "spend": 0, "stages": []}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = OfflineOwnerTests()
    case.setUp()
    f = case.f
    text = "Exact synthetic note: <img src=x>\n第二行"
    revised = "Corrected exact note: <img src=x>\n第二行"
    subject = "Hello from offline"
    try:
        case.build_offline()
        case.session.close()
        f.pilot.sms_adapter = None

        def rows():
            with f.store.read_db() as db:
                return [
                    dict(r)
                    for r in db.execute(
                        "SELECT context,subject,body FROM studio_offline_handoff WHERE account_id=? ORDER BY context,subject",
                        (f.account,),
                    )
                ]

        def effects():
            with f.store.read_db() as db:
                return {
                    t: [tuple(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY rowid")]
                    for t in ("home_drafts", "tasks", "messages", "memories", "company_facts", "usage")
                }

        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected external provider request")
            ) as outbound,
            browser(chrome, output, profile_prefix="vance-offline-handoff-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

            def connect(lab):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof el==='function'"
                    ),
                    seconds=25,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js(
                    "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-offline-handoff-panel').closest('details').open=true"
                )
                until(lambda: js("!el('send').disabled"))

            def turn(lab, command, expected=None):
                until(lambda: js("!el('send').disabled"))
                js(
                    f"el('text').value={json.dumps(command)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")
                if expected:
                    until(
                        lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})"), seconds=20
                    )
                until(
                    lambda: lab.session is not None and not lab.session.busy and lab.session.reply is None,
                    seconds=20,
                )
                until(lambda: js("!el('send').disabled"))

            def empty():
                return js(
                    "el('studio-offline-handoff-body').hidden&&!el('studio-offline-handoff-subject').value&&!el('studio-offline-handoff-text').value&&el('studio-offline-handoff-list').options.length===0"
                )

            def hidden():
                return empty() and js(
                    "el('studio-offline-handoff-panel').hidden&&el('studio-offline-handoff-inspect').disabled"
                )

            def inspect():
                js("el('studio-offline-handoff-panel').closest('details').open=true")
                until(
                    lambda: js(
                        "!el('studio-offline-handoff-panel').hidden&&!el('studio-offline-handoff-inspect').disabled"
                    )
                )
                click("#studio-offline-handoff-inspect")
                until(
                    lambda: js(
                        "!el('studio-offline-handoff-body').hidden&&!el('studio-offline-handoff-status').textContent.includes('Checking')"
                    )
                )

            def edit(field, value):
                js(
                    f"{{const e=el('studio-offline-handoff-{field}');e.value={json.dumps(value)};e.dispatchEvent(new Event('input',{{bubbles:true}}));}}"
                )

            def new(title, body):
                click("#studio-offline-handoff-new")
                edit("subject", title)
                edit("text", body)
                click("#studio-offline-handoff-save")
                until(
                    lambda: js(
                        "el('studio-offline-handoff-status').textContent==='Saved locally. Nothing is queued or sent.'"
                    )
                )

            def open_note():
                click("#studio-offline-handoff-open")
                until(
                    lambda: js("el('studio-offline-handoff-status').textContent==='Opened exact local note.'")
                )

            def leave():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()

            with room(case.pilot) as lab:
                connect(lab)
                assert hidden() and js("qaHandoff.ready.at(-1)")
                turn(lab, "Company on personal", "Company is on in personal")
                inspect()
                assert js("el('home-drafts').hidden&&el('studio-offline-handoff-list').options.length===0")
                before = effects()
                new(subject, text)
                assert (
                    rows() == [{"context": "personal", "subject": subject, "body": text}]
                    and effects() == before
                )
                assert js(
                    "!el('studio-offline-handoff-panel').querySelector('img,script')&&el('studio-offline-handoff-transfer').hidden"
                )
                js("window.duplicate=qaHandoff.last;ws.send(duplicate)")
                until(lambda: js("qaHandoff.inbound.at(-1).status==='unavailable'"))
                assert len(rows()) == 1
                edit("text", revised)
                assert js("el('studio-offline-handoff-delete').disabled")
                click("#studio-offline-handoff-save")
                until(lambda: rows()[0]["body"] == revised)
                until(
                    lambda: js(
                        "el('studio-offline-handoff-status').textContent==='Saved locally. Nothing is queued or sent.'"
                    )
                )
                js("el('studio-offline-handoff-editor').scrollIntoView({block:'center'})")
                screenshot("offline-handoff-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=568,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('studio-offline-handoff-editor').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&el('studio-offline-handoff-save').getBoundingClientRect().height>=44"
                )
                screenshot("offline-handoff-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                mark("offline-local-save-edit-exact-no-task-duplicate-reject-mobile")
                turn(lab, "Company on habitat", "Company is on in habitat")
                assert empty()
                inspect()
                assert js("el('studio-offline-handoff-list').options.length===0")
                new("Habitat note", "This is a separate context")
                click("#priority")
                until(hidden)
                turn(lab, "Resume company", "Media controls are available again")
                assert empty()
                inspect()
                open_note()
                assert js("el('studio-offline-handoff-text').value==='This is a separate context'")
                js(
                    "Object.defineProperty(document,'hidden',{configurable:true,value:true});Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});document.dispatchEvent(new Event('visibilitychange'))"
                )
                assert hidden()
                js(
                    "delete document.hidden;delete document.visibilityState;document.dispatchEvent(new Event('visibilitychange'))"
                )
                turn(lab, "Company on drycrew", "Company is on in drycrew")
                assert hidden()
                turn(lab, "Company on personal", "Company is on in personal")
                leave()
                mark("private-scope-priority-hidden-drycrew-end")

            with room(case.pilot) as lab:
                connect(lab)
                assert empty()
                inspect()
                open_note()
                assert (
                    js(f"el('studio-offline-handoff-text').value==={json.dumps(revised)}")
                    and len(rows()) == 2
                )
                leave()
                mark("offline-restart-explicit-read-no-replay")

            # Rejoin ordinary Studio: same context, no implicit transfer or provider check.
            with room(f.pilot) as lab:
                connect(lab)
                assert empty() and not js("qaHandoff.ready.at(-1)")
                assert js("!el('home-drafts').open&&!el('home-subject').value&&!el('home-body').value")
                inspect()
                open_note()
                assert js(
                    "el('studio-offline-handoff-save').hidden&&el('studio-offline-handoff-text').readOnly"
                )
                assert js("el('studio-offline-handoff-transfer').disabled")
                turn(lab, "Company online")
                until(lambda: js("companyLink==='online'"))
                assert empty()
                inspect()
                open_note()
                before = effects()
                js("el('home-drafts').open=true")
                until(lambda: js("homeRequest===null"))
                js("el('home-subject').value='Do not overwrite'")
                click("#studio-offline-handoff-transfer")
                until(lambda: js("el('studio-offline-handoff-status').textContent.includes('not blank')"))
                assert js("el('home-subject').value==='Do not overwrite'&&!el('home-body').value")
                click("#home-new")
                click("#studio-offline-handoff-transfer")
                until(
                    lambda: js(
                        "el('studio-offline-handoff-status').textContent.includes('unsaved home editor')"
                    )
                )
                assert js(
                    f"el('home-subject').value==={json.dumps(subject)}&&el('home-body').value==={json.dumps(revised)}&&el('home-to').value===''&&homeDraft===null"
                )
                assert effects() == before
                js("el('home-drafts').scrollIntoView({block:'center'})")
                screenshot("explicit-unsaved-home-transfer")
                click("#studio-offline-handoff-delete")
                assert rows()[1]["body"] == revised
                click("#studio-offline-handoff-delete-confirm")
                until(lambda: len(rows()) == 1)
                assert (
                    rows()[0]["context"] == "habitat"
                    and js(f"el('home-body').value==={json.dumps(revised)}")
                    and effects() == before
                )
                leave()
                mark("normal-link-explicit-blank-editor-transfer-no-recipient-task-delete-independent")

            with room(case.pilot) as lab:
                connect(lab)
                turn(lab, "Company on habitat", "Company is on in habitat")
                inspect()
                open_note()
                with f.store.db() as db:
                    db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (f.account,))
                js("studioRefresh()")
                until(hidden, seconds=20)
                js("el('studio-offline-handoff-inspect').click()")
                assert hidden()
                if js("el('studio-header-state').textContent!=='Session ended'"):
                    leave()
                mark("actual-owner-revoke-retires-private-view")

            with TemporaryDirectory(prefix="vance-offline-handoff-crew-") as folder:
                s = Store(Path(folder) / "pilot.sqlite3", clock=time.time)
                s.register_local("crew-handoff-fixture", "America/Chicago")
                model = LocalModel()
                crew = Pilot(s, reasoner=model, sms_adapter=None, daily_model_calls=0)
                try:
                    with crew_room(crew, "crew-handoff-fixture") as lab:
                        try:
                            connect(lab)
                            turn(lab, "Company on personal", "Context: personal.")
                            assert hidden()
                            leave()
                        finally:
                            rpc("Page.navigate", url="about:blank")
                            assert lab.idle.wait(10)
                    assert not model.calls
                finally:
                    crew.close()
                mark("independent-crew-excluded")
            assert outbound.call_count == 0
        assert not case.model.calls
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
        mark("closed", complete=True, provider_calls=0, model_calls=0, browser_closed=True)
        return report
    finally:
        case.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

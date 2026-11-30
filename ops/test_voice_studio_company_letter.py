"""Disposable Chromium proof for the temporary local Company writing space."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot import canvas_provider as canvas
from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel, OfflineOwnerTests
import test_pilot_canvas_provider as canvas_fixture
from test_voice_studio_company_word_game import crew_room
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


OBSERVE = r"""(()=>{
 const Native=window.WebSocket;window.qaLetter={out:[],ready:[],interrupted:[],copies:[]};
 Object.defineProperty(navigator,'clipboard',{value:{writeText:value=>{qaLetter.copies.push(value);return Promise.resolve();}}});
 window.WebSocket=class extends Native{
  constructor(...args){super(...args);this.addEventListener('message',({data})=>{
   if(typeof data!=='string')return;const v=JSON.parse(data);
   if(v.type==='ready')qaLetter.ready.push({game:v.studio_word_game===true,offline:v.studio?.offline===true,crew:v.priority_control===true});
   if(v.type==='interrupted')qaLetter.interrupted.push(v.generation);
  });}
  send(data){if(typeof data==='string')qaLetter.out.push(data);return super.send(data);}
 };
})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {"complete": False, "spend": 0, "stages": [], "synthetic_clipboard": True}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = OfflineOwnerTests()
    case.setUp()
    f, g = case.f, case.g
    sentinel = "Synthetic home note: <img src=x>"
    try:
        f.now = time.time()
        f.publish(expires_at=f.now + 3600)
        g.canvas.publish(
            f.account,
            expected_revision=g.canvas.revision(f.account),
            expected_epoch=f.store.canvas_owner_epoch(f.account),
            origin=canvas_fixture.ORIGIN,
            canvas_user_id=canvas_fixture.PRINCIPAL,
            scopes=(canvas.COURSES_SCOPE,),
            access_token=canvas_fixture.TOKEN,
            expires_at=f.now + 3600,
        )
        g.publish()
        epochs = case.peer_epochs()
        case.build_offline()
        case.session.close()
        f.pilot.sms_adapter = None

        def journal():
            with f.store.read_db() as db:
                return "\n".join(db.iterdump())

        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected provider request")
            ) as outbound,
            browser(chrome, output, profile_prefix="vance-company-letter-chrome-") as (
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
                js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
                until(lambda: js("!el('send').disabled"), seconds=20)

            def turn(lab, text, expected):
                until(lambda: js("!el('send').disabled"), seconds=20)
                js(
                    f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")
                until(lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})"), seconds=20)
                until(
                    lambda: lab.session is not None and lab.session.reply is None and not lab.session.busy,
                    seconds=20,
                )

            def empty():
                return js(
                    "['greeting','update','question','closing','output'].every(n=>!el('studio-company-letter-'+n).value)&&el('studio-company-letter-editor').hidden"
                )

            def unavailable():
                return (
                    js("el('studio-company-letter-panel').hidden&&el('studio-company-letter-start').disabled")
                    and empty()
                )

            def open_note():
                js("el('studio-company-letter-panel').closest('details').open=true")
                until(
                    lambda: js(
                        "!el('studio-company-letter-panel').hidden&&!el('studio-company-letter-start').disabled"
                    )
                )
                click("#studio-company-letter-start")
                assert js("!el('studio-company-letter-editor').hidden")

            def enter(field, value):
                js(
                    f"{{const input=el('studio-company-letter-{field}');input.value={json.dumps(value)};input.dispatchEvent(new Event('input',{{bubbles:true}}));}}"
                )

            def leave():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert unavailable()

            with room(case.pilot) as lab:
                connect(lab)
                assert (
                    js(
                        "qaLetter.ready.at(-1).offline&&qaLetter.ready.at(-1).game&&!qaLetter.ready.at(-1).crew"
                    )
                    and unavailable()
                )
                turn(lab, "Company on personal", "Company is on in personal")
                open_note()
                before_wire = js("qaLetter.out.length")
                before_db = journal()
                enter("greeting", "Hi family,")
                enter("update", sentinel)
                enter("closing", "Take care.")
                exact = f"Hi family,\n\n{sentinel}\n\nTake care."
                assert js("el('studio-company-letter-output').value") == exact
                assert not js(
                    "!!el('studio-company-letter-panel').querySelector('img,script,a')||qaLetter.copies.length>0"
                )
                click("#studio-company-letter-copy")
                until(
                    lambda: js(
                        "el('studio-company-letter-status').textContent==='Copied locally. Nothing was sent.'"
                    )
                )
                assert js("qaLetter.copies") == [exact]
                click("#studio-company-letter-select")
                assert js(
                    "el('studio-company-letter-output').selectionEnd===el('studio-company-letter-output').value.length"
                )
                wire_types = js(f"qaLetter.out.slice({before_wire}).map(value=>JSON.parse(value).type)")
                same_db = journal() == before_db
                if wire_types or not same_db:
                    mark("unexpected-traffic-or-journal", wire_types=wire_types, unchanged_journal=same_db)
                assert not wire_types and same_db
                assert js(
                    f"!JSON.stringify(localStorage).includes({json.dumps(sentinel)})&&!JSON.stringify(sessionStorage).includes({json.dumps(sentinel)})&&!el('thread').textContent.includes({json.dumps(sentinel)})"
                )
                js("el('studio-company-letter-output').scrollIntoView({block:'center'})")
                screenshot("company-letter-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('studio-company-letter-output').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("company-letter-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                mark("literal-explicit-copy-selection-zero-wire-journal-model-mobile")

                js("el('studio-company-letter-panel').closest('details').open=false")
                until(unavailable)
                open_note()
                enter("update", sentinel)
                js(
                    "Object.defineProperty(document,'hidden',{configurable:true,value:true});Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});document.dispatchEvent(new Event('visibilitychange'))"
                )
                assert unavailable()
                js(
                    "delete document.hidden;delete document.visibilityState;document.dispatchEvent(new Event('visibilitychange'))"
                )
                open_note()
                enter("update", sentinel)
                old = js("generation")
                js("el('stop').click()")
                assert empty()
                until(
                    lambda: js(
                        f"wordGameStopPending===null&&generation>{old}&&qaLetter.interrupted.includes(generation)"
                    )
                )
                open_note()
                enter("update", sentinel)
                turn(lab, "Company on drycrew", "Company is on in drycrew")
                assert unavailable()
                turn(lab, "Company on habitat", "Company is on in habitat")
                open_note()
                enter("update", sentinel)
                click("#priority")
                until(unavailable)
                turn(lab, "Resume company", "Media controls are available again")
                assert empty()
                open_note()
                enter("update", sentinel)
                leave()
                assert js(f"!qaLetter.out.some(value=>value.includes({json.dumps(sentinel)}))")
                mark("collapse-hidden-stop-drycrew-priority-resume-end-no-replay")

            with room(case.pilot) as lab:
                connect(lab)
                open_note()
                assert js("!el('studio-company-letter-output').value")
                leave()
                mark("new-session-empty")

            with room(f.pilot) as lab:
                connect(lab)
                assert js("!qaLetter.ready.at(-1).game&&!qaLetter.ready.at(-1).offline") and unavailable()
                turn(lab, "Short game", "Let's try a word chain")
                assert unavailable()
                leave()
                mark("connected-owner-negative")

            with TemporaryDirectory(prefix="vance-company-letter-crew-") as folder:
                crew_store = Store(Path(folder) / "pilot.sqlite3", clock=time.time)
                crew_store.register_local("crew-letter-fixture", "America/Chicago")
                crew_model = LocalModel()
                crew = Pilot(crew_store, reasoner=crew_model, sms_adapter=None, daily_model_calls=20)
                try:
                    with crew_room(crew, "crew-letter-fixture") as lab:
                        try:
                            connect(lab)
                            assert (
                                js("!qaLetter.ready.at(-1).game&&qaLetter.ready.at(-1).crew")
                                and unavailable()
                            )
                            turn(lab, "Company on personal", "Context: personal.")
                            assert unavailable()
                            leave()
                        finally:
                            rpc("Page.navigate", url="about:blank")
                            assert lab.idle.wait(10)
                    assert not crew_model.calls
                finally:
                    crew.close()
                mark("separate-crew-profile-negative")
            assert outbound.call_count == 0

        assert not case.model.calls and case.peer_epochs() == epochs and sentinel not in journal()
        markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
        assert (
            len(markers) == 1
            and markers[0]["verified_closed"] is True
            and markers[0]["body_state"] == "completed"
        )
        mark(
            "closed",
            complete=True,
            provider_calls=0,
            model_calls=0,
            note_persisted=False,
            browser_closed=True,
            peer_grants_unchanged=True,
        )
        return report
    finally:
        case.doCleanups()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--chrome", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

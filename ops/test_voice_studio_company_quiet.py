"""Actual local authenticated quiet moment; no assistant/media/network work."""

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


OBSERVE = r"""(()=>{
 const Native=window.WebSocket,NativeAudio=window.Audio,clock=performance.now.bind(performance);
 window.qaQuiet={out:[],ready:[],offset:0,audio:0,speaks:0,states:0};
 Object.defineProperty(performance,'now',{value:()=>clock()+qaQuiet.offset});
 window.Audio=class extends NativeAudio{constructor(...a){super(...a);qaQuiet.audio++;}};
 const speak=speechSynthesis.speak.bind(speechSynthesis);speechSynthesis.speak=(...v)=>{qaQuiet.speaks++;return speak(...v);};
 window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='ready')qaQuiet.ready.push({game:v.studio_word_game===true,offline:v.studio?.offline===true,crew:v.priority_control===true});if(v.type==='studio-state')qaQuiet.states++;});}send(data){if(typeof data==='string')qaQuiet.out.push(JSON.parse(data).type);return super.send(data);}};
})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {"complete": False, "spend": 0, "stages": [], "clock_accelerated_at_expiry": True}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = OfflineOwnerTests()
    case.setUp()
    f = case.f
    try:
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
            browser(chrome, output, profile_prefix="vance-company-quiet-chrome-") as (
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
                    "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-company-quiet-panel').closest('details').open=true"
                )
                until(lambda: js("!el('send').disabled"))

            def turn(lab, text, expected=None):
                until(lambda: js("!el('send').disabled"))
                js(
                    f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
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
                    "el('studio-company-quiet-card').hidden&&!el('studio-company-quiet-time').textContent&&el('studio-company-quiet-duration-self').getAttribute('aria-pressed')==='true'"
                )

            def unavailable():
                return empty() and js(
                    "el('studio-company-quiet-panel').hidden&&el('studio-company-quiet-start').disabled"
                )

            def open_moment(duration="self"):
                js("el('studio-company-quiet-panel').closest('details').open=true")
                until(
                    lambda: js(
                        "!el('studio-company-quiet-panel').hidden&&!el('studio-company-quiet-start').disabled"
                    )
                )
                click(f"#studio-company-quiet-duration-{duration}")
                click("#studio-company-quiet-start")
                assert js(
                    "!el('studio-company-quiet-card').hidden&&document.activeElement===el('studio-company-quiet-finish')"
                )

            def leave():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert unavailable()

            with room(case.pilot) as lab:
                connect(lab)
                assert (
                    js("qaQuiet.ready.at(-1).offline&&qaQuiet.ready.at(-1).game&&!qaQuiet.ready.at(-1).crew")
                    and unavailable()
                )
                turn(lab, "Company on personal", "Company is on in personal")
                previous_states = js("qaQuiet.states")
                js("studioRefresh()")
                until(lambda: js(f"qaQuiet.states>{previous_states}"))
                before_db, before_wire, before_media = (
                    journal(),
                    js("qaQuiet.out.length"),
                    js("[qaQuiet.audio,qaQuiet.speaks]"),
                )
                js(
                    "el('text').value='Synthetic unsent composer draft';el('text').dispatchEvent(new Event('input',{bubbles:true}))"
                )
                open_moment()
                assert js(
                    "el('studio-company-quiet-time').textContent==='Your own pace'&&el('studio-company-quiet-progress').hidden&&el('text').value==='Synthetic unsent composer draft'"
                )
                click("#studio-company-quiet-finish")
                assert empty() and js(
                    "el('studio-company-quiet-status').textContent==='Finished. Nothing was saved.'"
                )
                open_moment("1")
                assert js(
                    "el('studio-company-quiet-time').textContent==='1:00'&&!el('studio-company-quiet-progress').hidden"
                )
                until(
                    lambda: js(
                        "el('studio-company-quiet-time').textContent==='0:59'&&el('studio-company-quiet-progress').value>0"
                    ),
                    seconds=3,
                )
                js("el('studio-company-quiet-card').scrollIntoView({block:'center'})")
                screenshot("quiet-moment-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=568,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('studio-company-quiet-card').scrollIntoView({block:'center'})")
                assert js(
                    "el('studio-company-quiet-finish').getBoundingClientRect().height>=44&&document.documentElement.scrollWidth<=innerWidth"
                )
                screenshot("quiet-moment-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                js("el('text').focus();qaQuiet.offset=60000")
                until(empty, seconds=3)
                assert js(
                    "el('studio-company-quiet-status').textContent.includes('Return when you like')&&document.activeElement===el('text')&&el('text').value==='Synthetic unsent composer draft'"
                )
                same_db = journal() == before_db
                wire = js(f"qaQuiet.out.slice({before_wire})")
                media = js("[qaQuiet.audio,qaQuiet.speaks]")
                if not same_db or wire or media != before_media:
                    mark(
                        "unexpected-routine-delta",
                        same_db=same_db,
                        wire_types=wire,
                        media_before=before_media,
                        media_after=media,
                    )
                assert same_db and not wire and media == before_media
                mark("self-paced-real-tick-accelerated-completion-no-media-or-wire-or-journal-mobile")

                # A local draft must not be discarded to start this routine.
                click("#studio-company-letter-start")
                js(
                    "el('studio-company-letter-update').value='Keep this draft';el('studio-company-letter-update').dispatchEvent(new Event('input',{bubbles:true}))"
                )
                until(lambda: js("el('studio-company-quiet-start').disabled"))
                assert js("el('studio-company-letter-output').value==='Keep this draft'")
                click("#studio-company-letter-clear")
                open_moment("3")
                click("#studio-company-letter-start")
                until(empty)
                assert js(
                    "!el('studio-company-letter-editor').hidden&&el('studio-company-quiet-start').disabled"
                )
                click("#studio-company-letter-clear")
                open_moment("5")
                click("#studio-word-game-start")
                until(
                    lambda: (
                        empty()
                        and js(
                            "el('studio-company-quiet-start').disabled&&el('studio-word-game-reply').textContent.length>0"
                        )
                    )
                )
                click("#studio-word-game-close")
                until(lambda: js("!el('studio-company-quiet-start').disabled"))
                mark("existing-letter-game-interlock-no-draft-discard")

                open_moment("3")
                js("el('studio-company-quiet-panel').closest('details').open=false")
                until(unavailable)
                open_moment("5")
                js(
                    "Object.defineProperty(document,'hidden',{configurable:true,value:true});Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});document.dispatchEvent(new Event('visibilitychange'))"
                )
                assert unavailable()
                js(
                    "delete document.hidden;delete document.visibilityState;document.dispatchEvent(new Event('visibilitychange'))"
                )
                open_moment("3")
                old = js("generation")
                click("#stop")
                until(empty)
                until(lambda: js(f"wordGameStopPending===null&&generation>{old}"))
                open_moment("5")
                turn(lab, "Company on drycrew", "Company is on in drycrew")
                assert unavailable()
                turn(lab, "Company on habitat", "Company is on in habitat")
                open_moment("3")
                click("#priority")
                until(unavailable)
                turn(lab, "Resume company", "Media controls are available again")
                assert empty()
                open_moment()
                leave()
                mark("collapse-hidden-acknowledged-stop-drycrew-habitat-priority-end-retire")

            with room(case.pilot) as lab:
                connect(lab)
                assert empty()
                open_moment("5")
                leave()
                mark("new-session-none-replayed")

            with room(f.pilot) as lab:
                connect(lab)
                assert js("!qaQuiet.ready.at(-1).offline&&!qaQuiet.ready.at(-1).game") and unavailable()
                turn(lab, "Company on personal")
                assert unavailable()
                leave()
                mark("connected-owner-excluded")

            with TemporaryDirectory(prefix="vance-company-quiet-crew-") as folder:
                crew_store = Store(Path(folder) / "pilot.sqlite3", clock=time.time)
                crew_store.register_local("crew-quiet-fixture", "America/Chicago")
                crew_model = LocalModel()
                crew = Pilot(crew_store, reasoner=crew_model, sms_adapter=None, daily_model_calls=0)
                try:
                    with crew_room(crew, "crew-quiet-fixture") as lab:
                        try:
                            connect(lab)
                            assert unavailable() and js(
                                "qaQuiet.ready.at(-1).crew&&!qaQuiet.ready.at(-1).game"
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
                mark("independent-crew-excluded")

            with room(case.pilot) as lab:
                connect(lab)
                turn(lab, "Company on personal", "Company is on in personal")
                open_moment("5")
                with f.store.db() as db:
                    db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (f.account,))
                js("studioRefresh()")
                until(unavailable, seconds=20)
                js("el('studio-company-quiet-start').click()")
                assert unavailable()
                if js("el('studio-header-state').textContent!=='Session ended'"):
                    leave()
                mark("actual-account-revoke-and-stale-control")

            assert outbound.call_count == 0
        assert not case.model.calls
        markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
        assert (
            len(markers) == 1
            and markers[0]["verified_closed"] is True
            and markers[0]["body_state"] == "completed"
        )
        mark("closed", complete=True, provider_calls=0, model_calls=0, browser_closed=True)
        return report
    finally:
        case.doCleanups()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--chrome", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

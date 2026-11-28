"""Real disposable Chromium: temporary offline Company word chain, no game journal."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from websockets.sync.server import serve

from imperium.pilot import canvas_provider as canvas
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel, OfflineOwnerTests
import test_pilot_canvas_provider as canvas_fixture
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


OBSERVE = r"""(()=>{
 const Native=window.WebSocket;window.qaGame={in:[],out:[],ready:[],errors:[],interrupted:[]};
 window.addEventListener('error',e=>qaGame.errors.push({name:e.error?.name||'resource',message:e.error?.message||'resource unavailable',line:e.lineno}));
 window.WebSocket=class extends Native{
  constructor(...args){super(...args);this.addEventListener('message',({data})=>{
    if(typeof data!=='string')return;const v=JSON.parse(data);
    if(typeof v.type==='string'&&v.type.startsWith('studio-word-game-'))qaGame.in.push(v);
    if(v.type==='interrupted')qaGame.interrupted.push(v.generation);
    if(v.type==='ready')qaGame.ready.push({game:v.studio_word_game===true,offline:v.studio?.offline===true,crew:v.priority_control===true});
  });}
  send(data){if(typeof data==='string'){const v=JSON.parse(data);if(typeof v.type==='string'&&v.type.startsWith('studio-word-game-'))qaGame.out.push(v);}
    return super.send(data);}
 };
})()"""


@contextmanager
def crew_room(pilot, account):
    lab = BrowserVoiceLab(pilot, account, port=0, lifetime=180, local_reviews=True)
    with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield lab
        finally:
            lab.idle.wait(5)
            server.shutdown()
            thread.join(3)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual disposable Chromium with synthetic owner/crew and RAM-only word game",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = OfflineOwnerTests()
    case.setUp()
    f, g = case.f, case.g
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
        peer_epochs = case.peer_epochs()
        case.build_offline()
        case.session.close()
        f.pilot.sms_adapter = None

        def journal(store):
            # No game-related SQL mutation whatsoever during game-only moves.
            names = (
                "messages",
                "local_voice_turns",
                "company_turns",
                "normal_turns",
                "company_facts",
                "memories",
                "tasks",
                "activity",
                "usage",
                "schedules",
                "studio_reminders",
            )
            with store.read_db() as db:
                return {
                    name: [tuple(row) for row in db.execute(f"SELECT * FROM {name} ORDER BY rowid")]
                    if db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
                    ).fetchone()
                    else []
                    for name in names
                }

        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected provider request")
            ) as outbound,
            browser(chrome, output, profile_prefix="vance-company-game-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

            def connect(lab):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                try:
                    until(
                        lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof qaGame!=='undefined'&&typeof el==='function'"), seconds=25
                    )
                except TimeoutError:
                    mark("connection-readiness-failed", readiness=js("({header:document.getElementById('studio-header-state')?.textContent,status:document.getElementById('status')?.textContent,el:typeof el,game:typeof window.VanceCompanyWordGamePanel,observer:typeof qaGame,ready:window.qaGame?.ready,errors:window.qaGame?.errors})"), host_session_exists=lab.session is not None)
                    raise
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));")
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

            def open_panel():
                js("el('studio-word-game-panel').closest('details').open=true")
                until(
                    lambda: js(
                        "!el('studio-word-game-panel').hidden&&!el('studio-word-game-start').disabled"
                    ),
                    seconds=20,
                )

            def game_turn(action, expected, *, rounds=None, word=None):
                before = js("qaGame.in.filter(v=>v.type==='studio-word-game-result').length")
                if word is not None:
                    js(f"el('studio-word-game-input').value={json.dumps(word)}")
                click(action)
                try:
                    until(
                        lambda: js(
                            f"qaGame.in.filter(v=>v.type==='studio-word-game-result').length==={before + 1}"
                        ),
                        seconds=15,
                    )
                except TimeoutError:
                    mark("game-turn-failed", turn_state=js("({status:el('studio-word-game-status').textContent,visible:!el('studio-word-game-panel').hidden,generation,scope:companyScope,stopPending:wordGameStopPending,recentIn:qaGame.in.slice(-4).map(v=>({type:v.type,generation:v.generation,scope:v.scope,game_generation:v.game_generation})),recentOut:qaGame.out.slice(-4).map(v=>({type:v.type,generation:v.generation,scope:v.scope,game_generation:v.game_generation})),interrupted:qaGame.interrupted.slice(-3),errors:qaGame.errors})"))
                    raise
                result = js("qaGame.in.filter(v=>v.type==='studio-word-game-result').at(-1)")
                assert result["accepted"] is True and set(result) == {
                    "type",
                    "scope",
                    "generation",
                    "panel",
                    "request",
                    "game_generation",
                    "accepted",
                    "active",
                    "rounds",
                }
                assert js(f"el('studio-word-game-reply').textContent.includes({json.dumps(expected)})")
                if rounds is not None:
                    assert result["rounds"] == rounds
                assert js("!el('studio-word-game-reply').querySelector('img,script,a,pre,input,button')")
                return result

            def hidden():
                return js("el('studio-word-game-panel').hidden||!el('studio-word-game-reply').textContent")

            def no_game_controls():
                return js("el('studio-word-game-panel').hidden&&el('studio-word-game-play').disabled")

            def leave():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert no_game_controls() and js("!el('studio-word-game-reply').textContent")

            def forged_start(panel="f" * 24):
                js(
                    f"ws.send(JSON.stringify({{type:'studio-word-game-turn',scope:companyScope,generation,panel:{json.dumps(panel)},request:'e'.repeat(24),command:'Short game'}}))"
                )

            with room(case.pilot) as lab:
                connect(lab)
                assert js("qaGame.ready.at(-1).game&&qaGame.ready.at(-1).offline&&!qaGame.ready.at(-1).crew")
                assert no_game_controls()
                forged_start()
                turn(lab, "Company on personal", "Company is on in personal")
                assert js("qaGame.in.filter(v=>v.type==='studio-word-game-reply').length===0")
                open_panel()
                turn(lab, "Short game", "The optional word chain is in Company & memory.")
                open_panel()
                before = journal(f.store)
                assert not case.model.calls and js(
                    "el('studio-word-game-note').textContent.includes('No saved history')"
                )
                first = game_turn("#studio-word-game-start", "moon", rounds=0)
                second = game_turn("#studio-word-game-play", "Tiger", rounds=1, word="nest")
                assert first["generation"] == second["generation"] and first["panel"] == second["panel"]
                assert second["game_generation"] == first["game_generation"] + 1
                wrong = game_turn("#studio-word-game-play", "start with R", rounds=1, word="apple")
                assert wrong["active"]
                fourth = game_turn("#studio-word-game-play", "Needle", rounds=2, word="rain")
                assert fourth["active"]
                assert journal(f.store) == before and not case.model.calls
                assert js(
                    "!el('thread').textContent.includes('Needle')&&!el('thread').textContent.includes('Tiger')&&el('studio-word-game-input').value===''"
                )
                assert js(
                    "['Tiger','Needle','Game word nest','Game word rain'].every(v=>!JSON.stringify(localStorage).includes(v)&&!JSON.stringify(sessionStorage).includes(v))"
                )
                assert js("el('studio-word-game-note').textContent==='Local choice \u00b7 Temporary \u00b7 No saved history'&&el('studio-word-game-status').textContent==='Round 2 of 8 \u00b7 Temporary game'")
                js("el('studio-word-game-panel').scrollIntoView({block:'center'})")
                screenshot("company-game-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('studio-word-game-panel').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("company-game-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                ended = game_turn("#studio-word-game-stop", "leave it", rounds=0)
                assert not ended["active"] and js("el('studio-word-game-play').disabled")
                assert journal(f.store) == before
                mark(
                    "playable-offline-game-zero-journal-model-and-mobile",
                    valid_moves=2,
                    invalid_retry=True,
                    zero_game_sql=True,
                )

                click("#studio-word-game-close")
                old_retired = js("qaGame.out.filter(v=>v.type==='studio-word-game-retire').at(-1)")
                fresh = game_turn("#studio-word-game-start", "moon", rounds=0)
                assert fresh["panel"] != first["panel"] and fresh["generation"] == first["generation"]
                js(
                    f"companyGamePanel.receive({json.dumps(old_retired | {'type': 'studio-word-game-retired'})});ws.send(JSON.stringify({json.dumps(old_retired)}))"
                )
                assert js("!el('studio-word-game-play').disabled")
                game_turn("#studio-word-game-play", "Tiger", rounds=1, word="nest")
                assert journal(f.store) == before
                js(
                    "Object.defineProperty(document,'hidden',{configurable:true,value:true});Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});document.dispatchEvent(new Event('visibilitychange'))"
                )
                assert no_game_controls() and hidden()
                js(
                    "delete document.hidden;delete document.visibilityState;document.dispatchEvent(new Event('visibilitychange'))"
                )
                open_panel()
                assert js("el('studio-word-game-play').disabled&&!el('studio-word-game-reply').textContent")
                game_turn("#studio-word-game-start", "moon", rounds=0)
                js("el('studio-word-game-panel').closest('details').open=false")
                until(no_game_controls)
                open_panel()
                assert js("el('studio-word-game-play').disabled&&!el('studio-word-game-reply').textContent")
                game_turn("#studio-word-game-start", "moon", rounds=0)
                previous_generation=js("generation")
                js("el('stop').click();if(wordGameStopPending!==null&&(!el('studio-word-game-panel').hidden||!el('studio-word-game-start').disabled))throw Error('game reopened before Stop acknowledgement')")
                until(lambda: js(f"wordGameStopPending===null&&generation>{previous_generation}&&qaGame.interrupted.includes(generation)"))
                until(
                    lambda: js(
                        "el('studio-word-game-play').disabled&&!el('studio-word-game-reply').textContent"
                    )
                )
                mark("retired-hidden-collapsed-stop-and-stale-panel-no-replay")

                open_panel()
                game_turn("#studio-word-game-start", "moon", rounds=0)
                turn(lab, "Company on drycrew", "Company is on in drycrew")
                assert no_game_controls()
                turn(lab, "Company on habitat", "Company is on in habitat")
                open_panel()
                assert js("el('studio-word-game-play').disabled&&!el('studio-word-game-reply').textContent")
                game_turn("#studio-word-game-start", "moon", rounds=0)
                click("#priority")
                until(no_game_controls)
                assert hidden()
                turn(lab, "Resume company", "Media controls are available again")
                open_panel()
                assert js("el('studio-word-game-play').disabled&&!el('studio-word-game-reply').textContent")
                game_turn("#studio-word-game-start", "moon", rounds=0)
                leave()
                mark("scope-drycrew-mute-resume-and-end-retirement")

            with room(case.pilot) as lab:
                connect(lab)
                open_panel()
                assert js("el('studio-word-game-play').disabled&&!el('studio-word-game-reply').textContent")
                game_turn("#studio-word-game-start", "moon", rounds=0)
                leave()
                mark("fresh-offline-session-no-replay")

            with room(f.pilot) as lab:
                connect(lab)
                assert js("!qaGame.ready.at(-1).game&&!qaGame.ready.at(-1).offline")
                assert no_game_controls()
                forged_start()
                turn(lab, "Short game", "Let's try a word chain")
                assert no_game_controls() and js(
                    "qaGame.in.filter(v=>v.type==='studio-word-game-reply').length===0"
                )
                turn(lab, "Company off", "Company is off")
                assert no_game_controls()
                leave()
                mark("normal-connected-company-keeps-existing-starter-game-panel-disabled")

            with TemporaryDirectory(prefix="vance-company-game-crew-") as folder:
                crew_store = Store(Path(folder) / "pilot.sqlite3", clock=time.time)
                crew_store.register_local("crew-game-fixture", "America/Chicago")
                crew_model = LocalModel()
                crew = Pilot(crew_store, reasoner=crew_model, sms_adapter=None, daily_model_calls=20)
                try:
                    with crew_room(crew, "crew-game-fixture") as lab:
                        try:
                            connect(lab)
                            assert js("!qaGame.ready.at(-1).game&&qaGame.ready.at(-1).crew")
                            forged_start()
                            turn(lab, "Company on personal", "Context: personal.")
                            assert no_game_controls() and js(
                                "qaGame.in.filter(v=>v.type==='studio-word-game-reply').length===0"
                            )
                            leave()
                        finally:
                            # Close the actual owned socket even if an assertion fails.
                            rpc("Page.navigate", url="about:blank")
                            assert lab.idle.wait(10), "crew host did not release its fixture profile"
                    assert not crew_model.calls
                finally:
                    crew.close()
                mark("crew-profile-negative-no-game-lane")
            assert outbound.call_count == 0

        assert case.peer_epochs() == peer_epochs
        assert not case.model.calls
        with f.store.read_db() as db:
            dumped = "\n".join(db.iterdump())
            for value in ("Game word nest", "Game word rain", "Tiger. Your turn", "Needle. Your turn"):
                assert value not in dumped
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
            provider_calls=0,
            model_calls=0,
            game_words_persisted=False,
            peer_grants_unchanged=True,
            browser_closed=True,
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

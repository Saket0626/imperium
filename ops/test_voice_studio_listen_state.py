"""Actual muted Chromium persistent owner Studio listen-only state.

Disposable normal and offline owners, synthetic text and PCM tone fixture.
Actual authenticated host, browser, playback acknowledgment and journal.
No native model or voice, physical microphone/listener or provider calls.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from imperium.pilot import studio_listen_state
from imperium.pilot.profiles import render_event, validate_communication
from imperium.pilot.store import encode
from imperium.pilot.studio_owner import build_owner_pilot
from probe_shared_offline_repair import journal
from test_voice_studio_presentation import INSTRUMENT, room
from test_voice_studio_spoken_wait import FixturePocket
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_local_voice as fixtures


ROOT = Path(__file__).resolve().parents[1]
START = "Could you just listen?"
RESUME = "You can answer now."
DRAFT = "An unsent draft about the observatory."
IGNORED = ("Send my private thought to Joe.", "Could you answer now and schedule another event?")
ORDINARY = "Tell me about the observatory."
ANSWER = "We can talk about the observatory."
PANEL = "studio-listen-only-state"
BUTTON = "studio-listen-resume"

OBSERVE = (
    INSTRUMENT
    + r""";
(()=>{
  const Socket=window.WebSocket;qa.listenFrames=[];
  window.WebSocket=class extends Socket{
    constructor(...args){super(...args);if(this.media)return;
      this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const row=JSON.parse(data);
        if(['turn','reply','listening-only','interrupted','context-changed'].includes(row.type))
          qa.listenFrames.push({type:row.type,generation:row.generation,text:row.text??null,
            state:row.studio_listening??null,action_id:row.action_id??null,request:row.request??null});
      });
    }
  };
})()
"""
)


def pins():
    paths = (
        "ops/test_voice_studio_listen_state.py",
        "ops/test_voice_studio_presentation.py",
        "ops/test_voice_studio_workflow.py",
        "ops/test_voice_studio_spoken_wait.py",
        "ops/studio_fixture_process.py",
        "prototype/imperium/pilot/studio_listen_state.py",
        "prototype/imperium/pilot/studio_listen_control.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/offline_owner.py",
        "prototype/imperium/pilot/studio_owner.py",
        "prototype/imperium/pilot/store.py",
        "prototype/imperium/pilot/voice_lab/studio-listen-panel.js",
        "prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/voice_lab/studio.js",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/studio.css",
        "prototype/imperium/pilot/voice_lab/speech-stream.js",
        "prototype/imperium/pilot/voice_lab/speech-worklet.js",
    )
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


def exercise(lab, chrome, output, f, renderer, action, original, mode, report):
    with browser(chrome, output, profile_prefix=f"vance-listen-state-{mode}-chrome-") as (
        rpc,
        js,
        click,
        screenshot,
    ):
        rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)
        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
        until(
            lambda: js(
                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
            ),
            seconds=25,
        )
        if js("!el('setup-skip').disabled&&!!el('setup-skip').getClientRects().length"):
            click("#setup-skip")
        until(lambda: js("!!neuralKey&&el('speak').checked&&!el('send').disabled"), seconds=15)
        rpc(
            "Runtime.evaluate",
            expression="window.VancePcmSpeech.prepare()",
            userGesture=True,
            returnByValue=True,
        )
        until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)
        assert js(f"el('{PANEL}').hidden&&el('{BUTTON}').disabled")
        calls = len(f.model.contexts)

        def unchanged(delta=0):
            assert len(f.model.contexts) == calls + delta
            if action is not None:
                assert f.store.task(action) == original

        def send(text, kind):
            until(lambda: js("!pending&&!replyIsPlaying()&&!el('send').disabled"), seconds=15)
            before = js("qa.listenFrames.length")
            js(f"el('text').value={json.dumps(text)};true")
            click("#send")
            until(
                lambda: js(f"qa.listenFrames.slice({before}).some(x=>x.type==={json.dumps(kind)})"),
                seconds=20,
            )
            return js(f"qa.listenFrames.slice({before}).filter(x=>x.type==={json.dumps(kind)}).at(-1)")

        def visible(active=True):
            until(lambda: js(f"el('{PANEL}').hidden==={json.dumps(not active)}"), seconds=8)

        def exact(frame, active):
            assert frame["state"] == studio_listen_state.frame(
                active, js("companyScope"), frame["generation"]
            )
            assert frame["action_id"] is None

        def settle(frame):
            until(
                lambda: any(
                    r["generation"] == frame["generation"] and r["state"] == "played"
                    for r in journal(f.store, lab.session.id)["turns"]
                ),
                seconds=20,
            )
            until(lambda: js("!pending&&!replyIsPlaying()"), seconds=10)

        try:
            entered = send(START, "reply")
            exact(entered, True)
            assert entered["text"] == render_event("listen_only_started", channel="voice")
            settle(entered)
            visible()
            until(lambda: js(f"!el('{BUTTON}').disabled"), seconds=5)
            assert renderer.records and js("qa.nodes.some(n=>n.signalAt!==null)")
            assert lab.session.listening_only(lab.session.context_generation())
            unchanged()
            report["gates"]["visible_after_ack_drain"] = True
            report["status_after_ack_drain"] = js("el('status').textContent")
            js(f"el('{PANEL}').scrollIntoView({{block:'center',behavior:'instant'}});true")
            screenshot("01-listening-visible")
            rpc("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
            js(f"el('{PANEL}').scrollIntoView({{block:'center',behavior:'instant'}});true")
            assert js(
                f"!el('{PANEL}').hidden&&el('{PANEL}').getBoundingClientRect().width<=innerWidth&&document.documentElement.scrollWidth<=innerWidth+1"
            )
            screenshot("02-listening-mobile")
            rpc("Emulation.clearDeviceMetricsOverride")
            report["gates"]["responsive_visible"] = True

            before = journal(f.store, lab.session.id)
            for text in IGNORED:
                ignored = send(text, "listening-only")
                exact(ignored, True)
                assert ignored["text"] is None
                visible()
                assert js(f"!el('thread').textContent.includes({json.dumps(text)})")
                assert journal(f.store, lab.session.id) == before
                unchanged()
            report["gates"]["ignored_ordinary_and_mixed_no_history_or_work"] = True

            generation = js("generation")
            count = js("qa.listenFrames.length")
            click("#stop")
            until(
                lambda: js(
                    f"qa.listenFrames.slice({count}).some(x=>x.type==='interrupted'&&x.generation>{generation}&&x.state?.active===true)"
                ),
                seconds=8,
            )
            until(lambda: js(f"!el('{PANEL}').hidden&&!el('{BUTTON}').disabled&&!pending"), seconds=8)
            assert lab.session.listening_only(lab.session.context_generation())
            unchanged()
            report["gates"]["stop_only_reprojects_listening_not_work_cancel"] = True

            js(f"el('text').value={json.dumps(DRAFT)};true")
            count = js("qa.listenFrames.length")
            click(f"#{BUTTON}")
            until(lambda: js(f"qa.listenFrames.slice({count}).some(x=>x.type==='reply')"), seconds=20)
            resumed = js(f"qa.listenFrames.slice({count}).filter(x=>x.type==='reply').at(-1)")
            exact(resumed, False)
            assert resumed["text"] == render_event("listen_only_resumed", channel="voice")
            assert js(
                f"qa.listenFrames.slice({count}).some(x=>x.type==='turn'&&x.text==={json.dumps(RESUME)})"
            )
            settle(resumed)
            visible(False)
            assert js(f"el('text').value==={json.dumps(DRAFT)}")
            assert not lab.session.listening_only(lab.session.context_generation())
            unchanged()
            report["gates"]["canonical_button_resumes_preserving_unsent_draft"] = True

            f.model.plan = {"reply": ANSWER, "action": None}
            ordinary = send(ORDINARY, "reply")
            exact(ordinary, False)
            assert ordinary["text"] == ANSWER
            settle(ordinary)
            unchanged(1)
            report["gates"]["ordinary_model_dialogue_restored"] = True

            exact(send(START, "reply"), True)
            until(lambda: js("!pending&&!replyIsPlaying()"), seconds=15)
            visible()
            prior_scope = js("companyScope")
            # Separate explicitly authorized context command, no model or provider.
            assert f.store.receive("owner", f"scope-{mode}", "Company on habitat") == "accepted"
            until(lambda: js(f"companyScope>{prior_scope}"), seconds=10)
            visible(False)
            unchanged(1)
            report["gates"]["scope_retires_listener_state"] = True
            click("#leave")
            until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=8)
            visible(False)
            report["gates"]["end_hides_state"] = True
        finally:
            report["browser"] = js(
                "({frames:qa.listenFrames,acks:qa.presentationAcks,media:qa.media,nodes:qa.nodes})"
            )
            report["visible_state"] = js(
                "({panel:document.getElementById('studio-listen-only-state')?.hidden??null,"
                "button:document.getElementById('studio-listen-resume')?.disabled??null,"
                "state:typeof listeningPanelState==='function'?listeningPanelState():null,"
                "localReview:studioLocalReview,offline:studioOwnerOffline,companyMute:companyMuted,"
                "browserMute,priorityPending:priorityPending!==null,status:el('status').textContent})"
            )
            report["journal"] = journal(f.store, lab.session.id)
            report["renderer_records"] = renderer.records


def scenario(chrome, output, mode, report):
    output.mkdir(parents=True)
    f = fixtures.LocalVoiceTests()
    f.setUp()
    action = original = None
    try:
        if mode == "normal":
            f.model.plan = {
                "reply": "I'll prepare that.",
                "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
            }
            action = f.turn("Propose Thursday")["action_id"]
            assert f.store.approve("owner", action)
            original = f.store.task(action)
            assert original["state"] == "waiting"
        f.session.close()
        if mode == "offline":
            f.pilot.close()
            f.pilot = build_owner_pilot(
                {"state_directory": Path(f.store.path).parent},
                f.store,
                f.model,
                "owner",
                allow_local_only=True,
                offline=True,
                daily_model_calls=20,
            )
        prefs = f.store.account("owner")["preferences"]
        prefs["communication"] = validate_communication(prefs.get("communication", {}))
        prefs["communication"]["voice"]["stock_voice_id"] = "pocket-alba"
        with f.store.db() as db:
            db.execute("UPDATE accounts SET preferences=? WHERE id='owner'", (encode(prefs),))
        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
            ) as outbound,
            room(f.pilot, FixturePocket(), report) as lab,
        ):
            exercise(lab, chrome, output, f, lab.speech_renderer, action, original, mode, report)
            assert outbound.call_count == 0
        with f.store.read_db() as db:
            assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == int(
                mode == "normal"
            )
            assert db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0] == 0
            assert not any(
                text in {r[0] for r in db.execute("SELECT content FROM messages")} for text in IGNORED
            )
        report["gates"]["no_real_provider_or_unexpected_action"] = True
    finally:
        f.pilot.close()
        f.doCleanups()
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = (
            len(markers) == 1
            and markers[0]["verified_closed"]
            and markers[0]["after"]["active"] == 0
            and markers[0]["root_wait"] == 0
        )


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    source = pins()
    report = {
        "complete": False,
        "source_sha256": source,
        "spend": 0,
        "native_model": False,
        "native_renderer": False,
        "physical_listener": False,
        "modes": {},
    }
    try:
        for mode in ("normal", "offline"):
            report["modes"][mode] = {"gates": {}}
            scenario(chrome, output / mode, mode, report["modes"][mode])
        report["complete"] = all(
            len(row["gates"]) == 9
            and all(row["gates"].values())
            and all(row.get(key) for key in ("chrome_closed", "relay_closed", "relay_worker_closed"))
            for row in report["modes"].values()
        )
    except BaseException as error:
        report["failure_type"] = type(error).__name__
        raise
    finally:
        report["source_unchanged"] = pins() == source
        report["complete"] = report["complete"] and report["source_unchanged"]
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(args.chrome, args.output)

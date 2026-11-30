"""Actual authenticated Studio prefix disclosure and exact-repeat control.

Disposable owner, fixture reasoner and synthetic PCM renderer only. Production
WebSocket, browser AudioWorklet/WS, visible reply and durable journal are real.
No native inference, provider, microphone, actual user data or human listening.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from probe_shared_offline_repair import journal
from probe_shared_spoken_correction import OBSERVATION
from test_pilot_revisions import RevisionTests
from test_pilot_voice_repeat import snapshot
from test_voice_studio_presentation import room
from test_voice_studio_spoken_wait import FixturePocket, tone
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
FIRST = "Zoë saw a lens ✨. The copper mount supports it. The far end is still visible."
SECOND = "The lens is copper. It has two supports."
FIRST_QUESTION = "Describe Zoë's telescope mount."
SECOND_QUESTION = "What about its geometry?"
SOURCES = (
    "ops/test_voice_studio_interrupted_reply.py",
    "ops/test_voice_interrupted_reply_ui.mjs",
    "ops/test_voice_studio_workflow.py",
    "ops/studio_fixture_process.py",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/voice_lab/index.html",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "prototype/imperium/pilot/voice_lab/studio.css",
    "prototype/imperium/pilot/voice_lab/studio.js",
    "prototype/imperium/pilot/voice_lab/speech-stream.js",
    "prototype/imperium/pilot/voice_lab/speech-worklet.js",
    "prototype/imperium/pilot/voice_lab/speech-tail-grouping.js",
)


def hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def exercise(lab, fixture, renderer, chrome, output, report):
    with browser(chrome, output, profile_prefix="vance-interrupted-reply-chrome-") as (
        rpc,
        js,
        click,
        screenshot,
    ):
        rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVATION)
        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
        until(
            lambda: js(
                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
            ),
            seconds=25,
        )
        click("#setup-skip")
        until(lambda: js("studioLocalReview&&!!neuralKey&&el('speak').checked"), seconds=12)
        rpc(
            "Runtime.evaluate",
            expression="window.VancePcmSpeech.prepare()",
            userGesture=True,
            returnByValue=True,
        )
        until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)
        js(
            "window.qa.stopClickedAt=null;document.addEventListener('click',e=>{if(e.target.closest?.('#stop'))qa.stopClickedAt=performance.now();},true)"
        )

        def send(text):
            until(lambda: js("!el('send').disabled&&!pending&&!replyIsPlaying()"), seconds=15)
            js(f"el('text').value={json.dumps(text)}")
            click("#send")

        def turns():
            return journal(fixture.store, lab.session.id)["turns"]

        fixture.model.plan = {"reply": FIRST, "action": None}
        send(FIRST_QUESTION)
        # Stop after the first complete exact range and the next real digital
        # worklet signal, but before the second synthetic range drains.
        until(
            lambda: js(
                "qa.nodes.length>=2&&qa.nodes[0].finished!==null&&qa.nodes[1].signalAt!==null&&qa.nodes[1].finished===null"
            ),
            seconds=18,
        )
        first_generation = js("qa.media[0].range.generation")
        boundary = js("qa.media[0].range.end")
        assert 0 < boundary < len(FIRST)
        assert renderer.records[0]["text"] == FIRST[:boundary]
        click("#stop")
        until(lambda: any(t["state"] == "interrupted" for t in turns()), seconds=12)
        saved = next(t for t in turns() if t["generation"] == first_generation)
        assert saved["heard"] == boundary and saved["assistant"] == FIRST[:boundary]
        card = js(
            """(()=>{const line=document.querySelector('#thread .entry.speech-interrupted'),note=document.querySelector('#thread .speech-interrupted-note');return {line:line?.textContent??null,prefix:line?.querySelector('.speech-reported-prefix')?.textContent??null,tail:line?.querySelector('.speech-unplayed-tail')?.textContent??null,note:note?.textContent??null,described:line?.getAttribute('aria-describedby')===note?.id};})()"""
        )
        assert card["line"] == "VANCE · generated reply: " + FIRST
        assert card["prefix"] == FIRST[:boundary] and card["tail"] == FIRST[boundary:]
        assert card["described"] and "not confirmed played" in card["note"]
        assert card["note"].endswith("visible text is not proof of hearing.")
        assert js("el('reply-copy-bar').hidden&&el('reply-repeat').disabled")
        assert not js(
            f"qa.events.some(e=>e.kind==='send-played'&&e.generation==={first_generation}&&e.complete===true)"
        )
        assert js("qa.nodes[1].disconnectAt!==null&&qa.nodes[1].finished===null")
        cancellation = js(
            "({click_to_worklet_disconnect_ms:qa.nodes[1].disconnectAt-qa.stopClickedAt,local_cancel_return_ms:samples.at(-1).stop_command_to_cancel_return_ms})"
        )
        assert cancellation["click_to_worklet_disconnect_ms"] >= 0
        assert cancellation["local_cancel_return_ms"] >= 0
        assert len(fixture.model.contexts) == 1
        report["gates"].append("partial-worklet-drain-exact-journal-and-visible-tail")
        report["partial"] = {
            "generation": first_generation,
            "confirmed": boundary,
            "total": len(FIRST),
            "card": card,
            **cancellation,
        }
        screenshot("interrupted-reply-exact-tail")

        # New ordinary input demonstrably receives only the retained prefix.
        fixture.model.plan = {"reply": SECOND, "action": None}
        send(SECOND_QUESTION)
        until(lambda: any(t["state"] == "played" and t["assistant"] == SECOND for t in turns()), seconds=18)
        until(lambda: js("!el('reply-copy-bar').hidden&&!el('reply-repeat').disabled"), seconds=12)
        history = fixture.model.contexts[-1]["history"]
        assistant = [row["content"] for row in history if row["role"] == "assistant"]
        assert FIRST[:boundary] in assistant and FIRST not in assistant
        assert len(fixture.model.contexts) == 2
        report["gates"].append("next-model-context-retains-only-confirmed-speech-prefix")
        screenshot("repeat-complete-reply-affordance")

        before = snapshot(fixture.store)
        js("el('text').value='My unsent draft stays here.'")
        click("#reply-repeat")
        until(
            lambda: (
                js("el('thread').textContent.includes('VANCE · repeated reply: ')")
                and js("!pending&&!replyIsPlaying()")
            ),
            seconds=20,
        )
        assert js(
            f"[...document.querySelectorAll('#thread .entry')].some(e=>e.textContent==={json.dumps('VANCE · repeated reply: ' + SECOND)})"
        )
        assert js("el('text').value==='My unsent draft stays here.'&&el('reply-repeat').disabled")
        assert snapshot(fixture.store) == before and len(fixture.model.contexts) == 2
        assert journal(fixture.store, lab.session.id)["tasks"] == 0
        assert js("qa.requests===0&&qa.installed===0&&qa.buffered===0")
        report["gates"].append("positive-complete-source-repeat-button-no-new-history-inference-or-work")
        screenshot("repeat-reply-no-model-no-work")
        click("#leave")
        until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=10)
        report["gates"].append("private-session-end-clears-reply")
        report["renderer_calls"] = renderer.records
        report["browser_events"] = js("qa.events")
        report["body_passed"] = True


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "body_passed": False,
        "gates": [],
        "physical_listener": False,
        "physical_microphone": False,
        "native_inference": False,
        "native_renderer": False,
        "real_provider_calls": 0,
        "spend": 0,
        "source_sha256": hashes(),
    }
    fixture = RevisionTests()
    fixture.setUp()
    fixture.session.close()
    try:
        renderer = FixturePocket()
        renderer.reply_pcm = tone(24000, 1.7, frequency=620)
        with (
            patch("requests.Session.send", side_effect=AssertionError("outside fixture")) as outbound,
            room(fixture.pilot, renderer, report) as lab,
        ):
            exercise(lab, fixture, renderer, chrome, output, report)
            assert not outbound.called
    finally:
        fixture.pilot.close()
        fixture.doCleanups()
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        report["sources_unchanged"] = hashes() == report["source_sha256"]
        report["complete"] = report["body_passed"] and all(
            report.get(k)
            for k in ("relay_closed", "relay_worker_closed", "chrome_closed", "sources_unchanged")
        )
        (output / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    assert report["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(args.chrome, args.out)

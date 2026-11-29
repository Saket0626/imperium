"""Actual Studio speed controls and renderer routes with disposable local PCM.

No physical hearing, native model, microphone or externally connected action.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from imperium.pilot import revisions
from test_voice_studio_presentation import INSTRUMENT, PROPOSAL, room, journal
import test_pilot_revisions as fixture_module
from test_voice_studio_spoken_wait import FixturePocket
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "ops/test_voice_studio_speed_control.py",
    "prototype/imperium/pilot/profiles.py",
    "prototype/imperium/pilot/revisions.py",
    "prototype/imperium/pilot/voice_conversation.py",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "prototype/imperium/pilot/voice_lab/studio.js",
)
AUDIO = (
    INSTRUMENT
    + r""";
(()=> {
  qa.speedMedia=[];
  const NativeAudio=window.Audio;
  window.Audio=class extends NativeAudio{
    constructor(url){
      super(url);
      this.record={rate:null,started:false,ended:false};
      qa.speedMedia.push(this.record);
      this.addEventListener('playing',()=>{this.record.rate=this.playbackRate;this.record.started=true;});
      this.addEventListener('ended',()=>{this.record.ended=true;});
    }
  };
})()
"""
)


def sources():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "physical_hearing": False,
        "steps": [],
        "source_sha256": sources(),
    }
    fixture = fixture_module.RevisionTests()
    fixture.setUp()
    fixture.session.close()
    renderer = FixturePocket()
    try:
        with (
            patch("requests.Session.send", side_effect=AssertionError("external provider")) as outbound,
            room(fixture.pilot, renderer, report) as lab,
            browser(chrome, output, profile_prefix="vance-speed-control-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=AUDIO)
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

            def send(text):
                until(lambda: js("!el('send').disabled&&!pending&&!replyIsPlaying()"), seconds=15)
                count = js("qa.presentationFrames.length")
                js(f"el('text').value={json.dumps(text)};true")
                click("#send")
                until(lambda: js("qa.presentationFrames.length") > count, seconds=20)
                frame = js("qa.presentationFrames.at(-1)")
                generation = frame["generation"]
                until(
                    lambda: any(
                        row["generation"] == generation and row["state"] == "played"
                        for row in journal(fixture.store, lab.session.id)["turns"]
                    ),
                    seconds=20,
                )
                until(lambda: js("!pending&&!replyIsPlaying()"), seconds=12)
                return frame

            first = send(PROPOSAL)
            action = first["action_id"]
            before = fixture.store.task(action)
            assert before["state"] == "proposed"
            calls = len(fixture.model.contexts)
            for text, speed in (
                ("Could you speak more slowly?", 0.9),
                ("Actually, could you talk a little faster?", 1.0),
                ("Talk faster, please.", 1.1),
                ("Actually, speak at your normal speed again.", 1.0),
            ):
                media_start = js("qa.speedMedia.length")
                stream_start = js("qa.media.length")
                renderer_start = len(renderer.records)
                frame = send(text)
                assert frame["action_id"] is None
                assert fixture.store.task(action) == before and len(fixture.model.contexts) == calls
                prefs = fixture.store.account("owner")["preferences"]["communication"]
                assert prefs["voice"]["speed"] == speed
                assert js("Number(el('studio-voice-speed').value)") == speed
                recorded = js(f"qa.speedMedia.slice({media_start})")
                records = renderer.records[renderer_start:]
                if speed != 1.0:
                    assert recorded and all(
                        row["started"] and row["ended"] and row["rate"] == speed for row in recorded
                    ), recorded
                    assert records and all(row["kind"] == "buffered" for row in records)
                else:
                    assert not recorded and js("qa.media.length") > stream_start
                    assert records and all(row["kind"] == "stream" for row in records)
                with fixture.store.read_db() as db:
                    assert not revisions.held(db, action)
                    assert db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0] == 0
                    assert (
                        db.execute(
                            "SELECT content FROM messages WHERE role='user' ORDER BY id DESC LIMIT 1"
                        ).fetchone()[0]
                        == text
                    )
                report["steps"].append(
                    {
                        "command": text,
                        "speed": speed,
                        "buffered": len(recorded),
                        "stream_chunks": len(records) if speed == 1.0 else 0,
                    }
                )
            assert fixture.calendar.writes == [] and not outbound.called
            assert js("qa.requests===0")
            js("el('studio-voice-speed').scrollIntoView({block:'center',behavior:'instant'})")
            screenshot("speed-reset-desktop")
            report["prior_work_unchanged"] = True
            report["model_calls_for_controls"] = len(fixture.model.contexts) - calls
            report["complete"] = True
    finally:
        fixture.pilot.close()
        fixture.doCleanups()
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = (
            len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["after"]["active"] == 0
        )
        report["sources_unchanged"] = sources() == report["source_sha256"]
        report["complete"] = report["complete"] and all(
            report.get(key)
            for key in ("relay_closed", "relay_worker_closed", "chrome_closed", "sources_unchanged")
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["complete"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

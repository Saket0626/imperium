"""Actual authenticated Studio local text/speech command browser verification.

Disposable owner, fixture model/Calendar connector and local PCM tone only.
The host, reply metadata, browser media lifecycle and journal are real.
No native inference, carrier/provider, microphone or physical hearing.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import threading
from unittest.mock import patch

from websockets.sync.server import serve

from imperium.pilot import revisions, studio_presentation
from imperium.pilot.local_voice import BrowserVoiceLab
from probe_shared_offline_repair import journal
from probe_shared_spoken_correction import OBSERVATION
import test_pilot_revisions as existing_revision_fixture
from test_voice_studio_spoken_wait import FixturePocket
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from run_shared_voice_studio import socket_closed


ROOT = Path(__file__).resolve().parents[1]
PROPOSAL = "Propose Practice on Thursday December 3 at 2 PM America/Chicago; invite sam@example.test and send all updates."
TEXT = "Actually, could you reply in text here?"
SPEECH = "Could you speak aloud again?"
ANSWER = "A telescope collects light to show distant objects."
MIXED = "Reply in text here and tell me about telescopes."
MIXED_REPAIR = "Actually, reply in text here and move it to Friday."

INSTRUMENT = (
    OBSERVATION
    + r""";
(()=>{
  qa.presentationFrames=[];qa.presentationAcks=[];
  const Socket=window.WebSocket;
  window.WebSocket=class extends Socket{
    constructor(...args){super(...args);if(this.media)return;
      this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const row=JSON.parse(data);
        if(row.type==='reply')qa.presentationFrames.push({generation:row.generation,request:row.request??null,
          text:row.text,action_id:row.action_id??null,presentation:row.studio_presentation??null});});
    }
    send(data){if(typeof data==='string'){const row=JSON.parse(data);
      if(['played','reply-presentation','reply-displayed'].includes(row.type))
        qa.presentationAcks.push({type:row.type,generation:row.generation,request:row.request??null,
          mode:row.mode??null,heard:row.heard??null,characters:row.characters??null,complete:row.complete??null});}
      return super.send(data);}
  };
})()
"""
)


def sources():
    paths = (
        "ops/test_voice_studio_presentation.py",
        "prototype/imperium/pilot/studio_presentation.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/voice_conversation.py",
        "prototype/imperium/pilot/revisions.py",
        "prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/speech-stream.js",
        "prototype/imperium/pilot/voice_lab/speech-worklet.js",
    )
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


@contextmanager
def room(pilot, renderer, report):
    lab = BrowserVoiceLab(
        pilot,
        "owner",
        port=0,
        lifetime=240,
        speech_renderer=renderer,
        local_reviews=True,
    )
    try:
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield lab
            finally:
                if lab.connection is not None:
                    lab.connection.close()
                idle = lab.idle.wait(10)
                server.shutdown()
                thread.join(5)
                report["relay_worker_closed"] = not thread.is_alive()
                assert idle and report["relay_worker_closed"]
    finally:
        report["relay_closed"] = lab.port > 0 and socket_closed(lab.port)


def exercise(lab, fixture, renderer, chrome, output, report):
    with browser(chrome, output, profile_prefix="vance-studio-presentation-chrome-") as (
        rpc,
        js,
        click,
        screenshot,
    ):
        rpc("Page.addScriptToEvaluateOnNewDocument", source=INSTRUMENT)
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

        def turns():
            return journal(fixture.store, lab.session.id)["turns"]

        def send(text):
            until(lambda: js("!el('send').disabled&&!pending&&!replyIsPlaying()"), seconds=15)
            before = js("qa.presentationFrames.length")
            js(f"el('text').value={json.dumps(text)};true")
            click("#send")
            until(lambda: js("qa.presentationFrames.length") > before, seconds=20)
            return js("qa.presentationFrames.at(-1)")

        def settle(frame, state):
            generation = frame["generation"]
            until(
                lambda: any(row["generation"] == generation and row["state"] == state for row in turns()),
                seconds=20,
            )
            until(lambda: js("!pending&&!replyIsPlaying()"), seconds=10)
            return next(row for row in turns() if row["generation"] == generation)

        def check_presentation(frame, mode):
            assert frame["action_id"] is None
            assert frame["presentation"] == studio_presentation.presentation_frame(mode, js("companyScope"))
            assert frame["text"] == studio_presentation.acknowledgment(mode)
            return frame["generation"]

        def capture_toggle(name):
            js("el('speak').scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});true")
            screenshot(name)

        try:
            first = send(PROPOSAL)
            action = first["action_id"]
            assert action is not None and first["presentation"] is None
            settle(first, "played")
            before = fixture.store.task(action)
            assert before["state"] == "proposed"
            calls = len(fixture.model.contexts)
            existing_reads = list(fixture.calendar.reads)
            existing_count = len(renderer.records)
            media_count = js("qa.media.length")
            report["gates"]["prior_exact_calendar_proposal"] = True

            frame = send(TEXT)
            generation = check_presentation(frame, "text")
            assert js("!el('speak').checked&&!speechRequested")
            displayed = settle(frame, "displayed")
            assert (
                displayed["user"] == TEXT
                and displayed["assistant"] == frame["text"]
                and displayed["heard"] == 0
            )
            assert len(renderer.records) == existing_count and js("qa.media.length") == media_count
            acknowledgments = js(f"qa.presentationAcks.filter(r=>r.generation==={generation})")
            assert any(
                row["type"] == "reply-presentation" and row["mode"] == "text" for row in acknowledgments
            )
            assert any(
                row["type"] == "reply-displayed" and row["characters"] == len(frame["text"])
                for row in acknowledgments
            )
            assert not any(row["type"] == "played" for row in acknowledgments)
            assert len(fixture.model.contexts) == calls
            assert fixture.store.task(action) == before
            assert fixture.calendar.reads == existing_reads and fixture.calendar.writes == []
            with fixture.store.read_db() as db:
                assert not revisions.held(db, action)
                assert db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0] == 0
            report["gates"]["local_text_before_reply_and_exact_displayed_not_heard"] = True
            capture_toggle("presentation-text-only")

            fixture.model.plan = {"reply": ANSWER, "action": None}
            ordinary = send("What is a telescope?")
            assert ordinary["presentation"] is None and ordinary["text"] == ANSWER
            settle(ordinary, "displayed")
            assert len(renderer.records) == existing_count and js("qa.media.length") == media_count
            assert len(fixture.model.contexts) == calls + 1
            report["gates"]["ordinary_next_turn_stays_text_only"] = True

            frame = send(SPEECH)
            generation = check_presentation(frame, "speech")
            assert js("el('speak').checked&&speechRequested")
            played = settle(frame, "played")
            assert (
                played["user"] == SPEECH
                and played["assistant"] == frame["text"]
                and played["heard"] == len(frame["text"])
            )
            assert len(renderer.records) > existing_count and js("qa.nodes.some(n=>n.signalAt!==null)")
            acknowledgments = js(f"qa.presentationAcks.filter(r=>r.generation==={generation})")
            assert any(row["type"] == "played" and row["complete"] is True for row in acknowledgments)
            assert len(fixture.model.contexts) == calls + 1 and fixture.store.task(action) == before
            assert fixture.calendar.reads == existing_reads and fixture.calendar.writes == []
            report["gates"]["same_browser_speech_restored_before_reply_no_model"] = True
            capture_toggle("presentation-speech-restored")

            # Manual checkbox remains authoritative; this is an ordinary
            # user action, not a persistent or external channel preference.
            click("#speak")
            assert js("!el('speak').checked&&!speechRequested")
            before_manual = len(renderer.records)
            typed = send("Explain a telescope.")
            settle(typed, "displayed")
            assert typed["presentation"] is None and len(renderer.records) == before_manual
            click("#speak")
            assert js("el('speak').checked&&speechRequested")
            mixed = send(MIXED)
            assert mixed["presentation"] is None and mixed["text"] == ANSWER
            settle(mixed, "played")
            assert len(renderer.records) > before_manual
            assert fixture.model.contexts[-1]["history"][-1]["content"] == MIXED
            report["gates"]["manual_checkbox_and_mixed_ordinary_request_unchanged"] = True
            assert fixture.store.task(action) == before
            with fixture.store.read_db() as db:
                assert not revisions.held(db, action)
                assert db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0] == 0
                assert (
                    db.execute(
                        "SELECT COUNT(*) FROM tasks WHERE kind='sms' AND json_extract(args,'$.voice_handoff')=1"
                    ).fetchone()[0]
                    == 0
                )
            report["gates"]["prior_action_unchanged_through_all_presentation_controls"] = True

            # A truly mixed correction must not become a presentation
            # change. The existing revision workflow remains authoritative.
            fixture.model.plan = {"reply": "Which exact date should change?", "action": None}
            correction = send(MIXED_REPAIR)
            assert correction["presentation"] is None and js("el('speak').checked&&speechRequested")
            settle(correction, "played")
            with fixture.store.read_db() as db:
                assert db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0] > 0
            assert fixture.calendar.writes == []
            report["gates"]["material_mixed_correction_uses_existing_revision_not_local_toggle"] = True
            report["completed"] = all(report["gates"].values())
        finally:
            report["gates"]["no_real_provider_or_handoff"] = fixture.calendar.writes == []
            report["browser"] = js(
                "({frames:qa.presentationFrames,acks:qa.presentationAcks,media:qa.media,nodes:qa.nodes,events:qa.events})"
            )
            report["journal"] = turns()
            report["renderer_records"] = renderer.records
            report["model_calls"] = len(fixture.model.contexts)
            if not js("el('leave').disabled"):
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=5)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "completed": False,
        "gates": {},
        "physical_listener": False,
        "native_model": False,
        "native_renderer": False,
        "physical_microphone": False,
        "source_sha256": sources(),
        "relay_closed": False,
    }
    fixture = existing_revision_fixture.RevisionTests()
    fixture.setUp()
    fixture.session.close()
    try:
        renderer = FixturePocket()
        with (
            patch("requests.Session.send", side_effect=AssertionError("outside provider")) as outbound,
            room(fixture.pilot, renderer, report) as lab,
        ):
            exercise(lab, fixture, renderer, chrome, output, report)
            assert not outbound.called
        with fixture.store.read_db() as db:
            assert (
                db.execute(
                    "SELECT COUNT(*) FROM tasks WHERE kind='sms' AND json_extract(args,'$.voice_handoff')=1"
                ).fetchone()[0]
                == 0
            )
        assert "studio_presentation" not in json.dumps(fixture.store.account("owner")["preferences"])
        report["gates"]["no_persisted_presentation_or_sms_outbox"] = True
    finally:
        fixture.pilot.close()
        fixture.doCleanups()
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        report["sources_unchanged"] = sources() == report["source_sha256"]
        report["completed"] = (
            report["completed"]
            and all(report["gates"].values())
            and all(report.get(key) for key in ("relay_closed", "chrome_closed", "sources_unchanged"))
        )
        (output / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    print(
        json.dumps(
            {
                key: report.get(key)
                for key in ("completed", "gates", "relay_closed", "chrome_closed", "sources_unchanged")
            },
            indent=2,
        )
    )
    assert report["completed"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(args.chrome, args.out)

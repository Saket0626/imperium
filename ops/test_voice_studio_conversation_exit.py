"""Actual Studio browser: leave a conversation without a follow-up or work cancellation.

Tests literal standalone endings against the shared voice host with a
disposable owner, a model fixture and an independently approved pending
Calendar action. Company is exercised in a separate private fixture. No
microphone, physical listening, carrier, provider HTTP or actual model calls.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from imperium.pilot.company_controls import configure, settings
from imperium.pilot.profiles import render_event
from test_voice_studio_presentation import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_presence as company_fixture
import test_pilot_revisions as revision_fixture


ROOT = Path(__file__).resolve().parents[1]
OWNED = (
    "ops/test_voice_studio_conversation_exit.py",
    "prototype/imperium/pilot/profiles.py",
    "prototype/imperium/pilot/revisions.py",
    "prototype/tests/test_pilot_conversation_exit.py",
)
SHARED = (
    "prototype/imperium/pilot/store.py",
    "prototype/imperium/pilot/voice_conversation.py",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/presence.py",
    "prototype/imperium/pilot/voice_lab/index.html",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "ops/test_voice_studio_workflow.py",
    "ops/test_voice_studio_presentation.py",
)


def pins(paths):
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


OBSERVE = r"""(()=>{
  const Native=window.WebSocket;window.qaExit=[];
  window.WebSocket=class extends Native{
    constructor(...args){super(...args);this.addEventListener('message',({data})=>{
      if(typeof data!=='string')return;const row=JSON.parse(data);
      if(['turn','reply','listening-only'].includes(row.type))qaExit.push({type:row.type,generation:row.generation,text:row.text??null,action_id:row.action_id??null,timing:row.timing??null});
    });}
  };
})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "evidence": "actual owned Chromium and shared Studio host; disposable synthetic fixtures",
        "spend": 0,
        "provider_calls": 0,
        "native_inference": False,
        "physical_hearing": False,
        "source_sha256": pins(OWNED),
        "shared_source_sha256_start": pins(SHARED),
        "stages": [],
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = revision_fixture.RevisionTests()
    f.setUp()
    c = company_fixture.PresenceTests()
    c.setUp()
    try:
        action = f.proposal()
        assert f.store.approve("owner", action)
        pending = f.store.task(action)
        assert pending["state"] == "waiting"
        f.session.close()
        c.sms("Company on habitat")
        draft = c.queued()
        configure(c.store, "owner", "habitat", "Company check-ins daily at 18:00 America/Chicago")
        opted_in = settings(c.store, "owner", "habitat")

        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
            ) as outbound,
            browser(chrome, output, profile_prefix="vance-conversation-exit-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

            def enter(lab):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                    ),
                    seconds=25,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                until(lambda: js("!el('send').disabled"), seconds=15)
                js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));true")

            def send(text, lab, store):
                until(lambda: js("!pending&&!replyIsPlaying()&&!el('send').disabled"), seconds=15)
                before = js("qaExit.length")
                js(f"el('text').value={json.dumps(text)};true")
                click("#send")
                until(lambda: js(f"qaExit.slice({before}).some(x=>x.type==='reply')"), seconds=15)
                frame = js(f"qaExit.slice({before}).find(x=>x.type==='reply')")
                assert frame["action_id"] is None
                until(
                    lambda: js(
                        f"[...document.querySelectorAll('#thread .entry')].some(e=>e.textContent==={json.dumps('VANCE · text only: ' + frame['text'])})"
                    )
                )

                # The result is actually presented and the host has committed
                # its display receipt, not merely emitted a WebSocket frame.
                def displayed():
                    with store.read_db() as db:
                        row = db.execute(
                            "SELECT state FROM local_voice_turns WHERE session_id=? AND generation=?",
                            (lab.session.id, frame["generation"]),
                        ).fetchone()
                        return bool(row and row[0] == "displayed")

                until(displayed, seconds=15)
                return frame

            def leave():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))

            before_count = len(f.model.contexts)
            host_report = {}
            with room(f.pilot, None, host_report) as lab:
                enter(lab)
                f.model.plan = {
                    "reply": "Would you like to keep talking?",
                    "action": None,
                }
                for prompt in (
                    "That’s enough for now.",
                    "Can we stop talking now?",
                    "No more questions, please.",
                ):
                    frame = send(prompt, lab, f.store)
                    assert frame["text"] == render_event("ending", channel="voice")
                    assert frame["timing"]["model_ms"] == 0 and frame["timing"]["suppress_work_progress"]
                    assert f.store.task(action) == pending and len(f.model.contexts) == before_count
                screenshot("01-normal-stop-with-approved-work")
                mark("normal-display-no-question-no-model-approved-work-unchanged")
                f.model.plan = {
                    "reply": "That phrase suggests taking a conversational break.",
                    "action": None,
                }
                frame = send("What does 'let’s talk later' mean?", lab, f.store)
                assert frame["text"] == f.model.plan["reply"] and len(f.model.contexts) == before_count + 1
                assert f.store.task(action) == pending and f.calendar.writes == []
                mark("mixed-quoted-ordinary-question-still-model-driven")
                leave()
            assert host_report["relay_closed"] and host_report["relay_worker_closed"]

            before_count = len(c.model.contexts)
            company_report = {}
            with room(c.pilot, None, company_report) as lab:
                enter(lab)
                c.model.plan = {"reply": "Stay with me and keep talking?", "action": None}
                for prompt in ("I need some quiet time.", "I'd prefer some time alone.", "Let's talk later."):
                    frame = send(prompt, lab, c.store)
                    assert frame["text"] == "Okay. I'll leave you some space."
                    assert "?" not in frame["text"] and len(c.model.contexts) == before_count
                screenshot("02-company-respects-space")
                # A closing must not imply a durable mute or unsubscribe.
                c.model.plan = {"reply": "We can talk about the garden.", "action": None}
                frame = send("I'd like to talk about the garden now.", lab, c.store)
                assert frame["text"] == c.model.plan["reply"] and len(c.model.contexts) == before_count + 1
                assert settings(c.store, "owner", "habitat") == opted_in
                with c.store.read_db() as db:
                    assert (
                        dict(db.execute("SELECT * FROM home_drafts WHERE id=?", (draft["id"],)).fetchone())
                        == draft
                    )
                assert not c.mailbox.send_attempts and not c.actions()
                mark("company-space-then-reengagement-with-identical-private-draft-and-opt-in")
                leave()
            assert company_report["relay_closed"] and company_report["relay_worker_closed"]
            assert outbound.call_count == 0
        report["relays_closed"] = True
    except BaseException as error:
        report["failure_type"] = type(error).__name__
        raise
    finally:
        c.doCleanups()
        f.doCleanups()
        marks = [
            json.loads(path.read_text(encoding="utf8")) for path in output.glob("browser-ownership-*.json")
        ]
        report["chrome_closed"] = bool(
            len(marks) == 1 and marks[0]["verified_closed"] and marks[0]["after"]["active"] == 0
        )
        report["owned_source_unchanged"] = pins(OWNED) == report["source_sha256"]
        report["shared_source_sha256_end"] = pins(SHARED)
        report["shared_source_unchanged"] = (
            report["shared_source_sha256_start"] == report["shared_source_sha256_end"]
        )
        report["complete"] = bool(
            len(report["stages"]) == 3
            and report.get("relays_closed")
            and report["chrome_closed"]
            and report["owned_source_unchanged"]
            and report["shared_source_unchanged"]
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(args.chrome, args.output)

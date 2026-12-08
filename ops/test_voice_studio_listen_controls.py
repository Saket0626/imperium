"""Actual authenticated Studio polite listening-only/resume browser contract.

Disposable synthetic owner and separately approved waiting fixture work;
no microphone, native audio/model, carrier, provider or spending. The
browser and shared host protocol are actual, not mocked.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from imperium.pilot.profiles import render_event
from test_voice_studio_presentation import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_local_voice as fixtures


ROOT = Path(__file__).resolve().parents[1]
START = "Could you just listen for now?"
RESUME = "Actually, you can respond now."
IGNORED = (
    "Actually, Friday.",
    "Send my private thought to Joe.",
    "Could you answer now and schedule another event?",
)
ORDINARY = "Tell me about the observatory."
ANSWER = "We can talk about the observatory."

INSTRUMENT = r"""(()=>{
  const Native=window.WebSocket;window.qaListen=[];
  window.WebSocket=class extends Native{
    constructor(...args){super(...args);this.addEventListener('message',({data})=>{
      if(typeof data!=='string')return;const row=JSON.parse(data);
      if(['turn','reply','listening-only'].includes(row.type))qaListen.push({type:row.type,generation:row.generation,text:row.text??null,action_id:row.action_id??null});
    });}
  };
})()"""


def pins():
    paths = (
        "ops/test_voice_studio_listen_controls.py",
        "ops/test_voice_studio_workflow.py",
        "ops/test_voice_studio_presentation.py",
        "prototype/imperium/pilot/studio_listen_control.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/store.py",
        "prototype/imperium/pilot/revisions.py",
    )
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


def exercise(lab, chrome, output, f, action_id, original, report):
    with browser(chrome, output, profile_prefix="vance-listen-controls-chrome-") as (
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
        until(lambda: js("!el('send').disabled"), seconds=15)
        if js("el('speak').checked&&!el('speak').disabled"):
            click("#speak")
        assert js("!el('speak').checked || el('speak').disabled")

        def send(text, kind):
            until(lambda: js("!pending&&!replyIsPlaying()&&!el('send').disabled"), seconds=10)
            before = js("qaListen.length")
            js(f"el('text').value={json.dumps(text)};true")
            click("#send")
            until(lambda: js(f"qaListen.slice({before}).some(x=>x.type==={json.dumps(kind)})"), seconds=12)
            return js(f"qaListen.slice({before})")

        frame = send(START, "reply")[-1]
        assert (
            frame["text"] == render_event("listen_only_started", channel="voice")
            and frame["action_id"] is None
        )
        assert lab.session.listening_only(lab.session.context_generation())
        assert len(f.model.contexts) == 1 and f.store.task(action_id) == original
        report["gates"]["polite_enter_without_model_or_work_change"] = True
        for text in IGNORED:
            rows = send(text, "listening-only")
            assert rows[-1]["type"] == "listening-only" and all(
                row["type"] == "listening-only" and row["text"] is None for row in rows
            )
            assert lab.session.listening_only(lab.session.context_generation())
            assert len(f.model.contexts) == 1 and f.store.task(action_id) == original
            assert js(f"!document.getElementById('thread').textContent.includes({json.dumps(text)})")
        screenshot("listen-only-status")
        report["gates"]["ignored_mixed_private_and_work_without_history"] = True
        frame = send(RESUME, "reply")[-1]
        assert (
            frame["text"] == render_event("listen_only_resumed", channel="voice")
            and frame["action_id"] is None
        )
        assert not lab.session.listening_only(lab.session.context_generation())
        assert len(f.model.contexts) == 1 and f.store.task(action_id) == original
        report["gates"]["polite_resume_without_model_or_work_change"] = True
        f.model.plan = {"reply": ANSWER, "action": None}
        frame = send(ORDINARY, "reply")[-1]
        assert frame["text"] == ANSWER and frame["action_id"] is None and len(f.model.contexts) == 2
        assert f.store.task(action_id) == original
        with f.store.read_db() as db:
            texts = {row[0] for row in db.execute("SELECT content FROM messages WHERE role='user'")}
            assert (
                set(IGNORED).isdisjoint(texts)
                and db.execute("SELECT COUNT(*) FROM action_revisions").fetchone()[0] == 0
            )
            assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == 1
        report["gates"]["ordinary_dialogue_restored_with_identical_waiting_action"] = True


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    source = pins()
    report = {
        "complete": False,
        "source_sha256": source,
        "spend": 0,
        "provider_calls": 0,
        "model_inference": False,
        "physical_listener": False,
        "gates": {},
    }
    f = fixtures.LocalVoiceTests()
    f.setUp()
    try:
        f.model.plan = {
            "reply": "I'll prepare that.",
            "action": {"name": "calendar.create", "arguments": {"summary": "Thursday"}},
        }
        action_id = f.turn("Propose Thursday")["action_id"]
        assert f.store.approve("owner", action_id)
        original = f.store.task(action_id)
        assert original["state"] == "waiting"
        f.session.close()
        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
            ) as outbound,
            room(f.pilot, None, report) as lab,
        ):
            exercise(lab, chrome, output, f, action_id, original, report)
            assert outbound.call_count == 0
        report["complete"] = len(report["gates"]) == 4
    except BaseException as error:
        report["failure_type"] = type(error).__name__
        raise
    finally:
        f.doCleanups()
        markers = [
            json.loads(path.read_text(encoding="utf8")) for path in output.glob("browser-ownership-*.json")
        ]
        report["chrome_closed"] = (
            len(markers) == 1
            and markers[0]["verified_closed"]
            and markers[0]["after"]["active"] == 0
            and markers[0]["root_wait"] == 0
        )
        report["source_unchanged"] = source == pins()
        report["complete"] = bool(
            report["complete"]
            and all(
                report.get(key)
                for key in ("chrome_closed", "source_unchanged", "relay_closed", "relay_worker_closed")
            )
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

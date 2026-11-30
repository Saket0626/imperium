"""Real authenticated browser replay of a prior actual native draft and exact local correction."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from replay_native_draft_time_revision import NATIVE_REPORT_SHA256
from test_pilot_local_review import LocalReviewTests
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output, source):
    raw = source.read_bytes()
    assert sha256(raw).hexdigest() == NATIVE_REPORT_SHA256
    native = json.loads(raw)
    prior, correction = [
        r for r in native["rows"] if r["phase"] == "draft-correction" and r["mode"] == "baseline"
    ]
    assert prior["case"] == "lee-exact-draft" and correction["case"] == "lee-corrected-draft"
    root = Path(__file__).resolve().parents[1]
    paths = (
        "ops/test_voice_studio_draft_time_revision.py",
        "prototype/imperium/pilot/draft_time_revision.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/voice_conversation.py",
        "prototype/imperium/pilot/store.py",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/voice.js",
    )

    def hashes():
        return {path: sha256((root / path).read_bytes()).hexdigest() for path in paths}

    frozen = hashes()
    output.mkdir(parents=True, exist_ok=False)
    f = LocalReviewTests()
    f.setUp()
    f.session.close()
    report = {
        "complete": False,
        "stages": [],
        "source_sha256": frozen,
        "native_source_sha256": NATIVE_REPORT_SHA256,
        "evidence": "Actual Chrome text display of pinned prior native draft fixture to deterministic host correction; no new native inference or physical hearing",
        "spend": 0,
        "real_provider_calls": 0,
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    try:
        f.model.plan = {"reply": prior["reply"], "action": None}
        with (
            patch("requests.Session.send", side_effect=AssertionError("unexpected external HTTP")) as network,
            room(f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-draft-revision-chrome-") as (rpc, js, click, shot),
        ):
            rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!document.getElementById('studio-onboarding').hidden"):
                click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.draftReplies=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='reply')draftReplies.push(v)}catch{}})"
            )

            def turn(text):
                js(
                    f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input'))"
                )
                click("#send")

            def displayed_count():
                with f.store.read_db() as db:
                    return db.execute(
                        "SELECT count(*) FROM local_voice_turns WHERE state='displayed'"
                    ).fetchone()[0]

            turn(prior["input"])
            until(lambda: displayed_count() == 1, seconds=20)
            assert js("draftReplies.at(-1).text") == prior["reply"]
            model_count = len(f.model.contexts)
            shot("01-original-native-draft")
            mark("actual-complete-browser-display-of-pinned-native-draft")
            with patch.object(
                f.model, "respond", side_effect=AssertionError("exact edit invoked model")
            ) as model:
                turn(correction["input"])
                until(lambda: displayed_count() == 2, seconds=20)
                reply = js("draftReplies.at(-1)")
                assert reply["text"] == correction["reply"] and reply["action_id"] is None
                assert (
                    reply["timing"]["planning_path"] == "exact-draft-time-revision-v1"
                    and reply["timing"]["model_ms"] == 0
                )
                assert (
                    not model.called
                    and len(f.model.contexts) == model_count
                    and not f.http.calls
                    and not network.called
                )
            with f.store.read_db() as db:
                assert db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0] == 0
            shot("02-exact-time-corrected")
            mark(
                "exact-no-send-correction-without-model-or-actions",
                host_reasoning_and_proposal_ms=reply["timing"]["reasoning_and_proposal_ms"],
                model_calls_after_draft=0,
                native_prior_reference_ms=correction["reply_text_ms"],
            )
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
        marker = [json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        assert len(marker) == 1 and marker[0]["verified_closed"] and marker[0]["body_state"] == "completed"
        assert frozen == hashes()
        mark("closed", complete=True, source_unchanged=True, owned_browser_closed=True)
    finally:
        f.doCleanups()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output, args.source), indent=2))

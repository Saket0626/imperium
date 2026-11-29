"""Actual authenticated Chrome explicit date repair and one fixture effect.

No native microphone, speech, model, provider credentials or live network.
The exact local review, approval, revision, connector and receipt are real
production code against synthetic Google HTTP state.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import time
from unittest.mock import patch

from test_pilot_local_review import LocalReviewTests
from test_pilot_revisions import FRIDAY, THURSDAY, Model
from test_voice_studio_presentation import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
INITIAL = "Propose Practice on Thursday December 3 at 2 PM America/Chicago; invite sam@example.test and send all updates."
CORRECTION = "No, I meant Friday December 4, 2026, same time."


def pins():
    files = (
        "ops/test_voice_studio_date_repair.py",
        "ops/test_voice_studio_workflow.py",
        "ops/test_voice_studio_presentation.py",
        "prototype/imperium/pilot/studio_date_repair.py",
        "prototype/imperium/pilot/revisions.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/local_review.py",
        "prototype/imperium/pilot/calendar_plan.py",
        "prototype/imperium/pilot/store.py",
        "prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/voice_lab/studio.js",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/studio.css",
        "prototype/tests/test_pilot_local_review.py",
        "prototype/tests/test_pilot_revisions.py",
        "prototype/tests/test_pilot_google.py",
    )
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in files}


def exercise(lab, f, chrome, output, report):
    with browser(chrome, output, profile_prefix="vance-date-repair-chrome-") as (rpc, js, click, shot):
        rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
        until(
            lambda: js(
                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
            ),
            seconds=25,
        )
        if js("!document.getElementById('studio-onboarding').hidden"):
            click("#setup-skip")
        js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
        until(lambda: js("document.body.dataset.stage==='room'&&!el('send').disabled"), seconds=12)
        js(
            "window.dateReviews=[];window.dateReplies=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review')dateReviews.push(v);if(v.type==='reply')dateReplies.push(v);}catch{}});true"
        )

        def send(text, previous=None):
            until(lambda: js("!pending&&!replyIsPlaying()&&!el('send').disabled"), seconds=12)
            before = js("dateReviews.length")
            js(f"el('text').value={json.dumps(text)};true")
            click("#send")
            try:
                until(
                    lambda: js(
                        f"dateReviews.length>{before}&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                    ),
                    seconds=18,
                )
            except TimeoutError as error:
                report["diagnostic"] = js(
                    "({reviews:dateReviews.length,replies:dateReplies.map(r=>({text:r.text,action_id:r.action_id})),region:document.getElementById('studio-action-region')?.innerText,status:el('status')?.textContent})"
                )
                raise error
            review = js("dateReviews.at(-1).review")
            assert review is not None and review["action_id"] != previous
            return review

        first = send(INITIAL)
        old = first["action_id"]
        assert first["operation"] == "calendar.create" and first["arguments"] == THURSDAY
        assert f.store.task(old)["state"] == "proposed" and f.http.create_count == 0 and not f.http.events
        js(
            "window.previousDateApprove=document.querySelector('.action-controls button.primary');document.getElementById('studio-action-region').scrollIntoView({block:'center'});true"
        )
        shot("01-thursday-original-review")
        report["gates"]["initial_exact_thursday_proposal"] = True
        calls = len(f.model.contexts)
        corrected = send(CORRECTION, old)
        new = corrected["action_id"]
        assert corrected["operation"] == "calendar.create" and corrected["arguments"] == FRIDAY
        assert (
            corrected["digest"] != first["digest"]
            and f.store.task(old)["state"] == "cancelled"
            and f.store.task(old)["approved_until"] is None
        )
        assert f.store.task(new)["state"] == "proposed" and f.store.task(new)["approved_until"] is None
        assert len(f.model.contexts) == calls and f.http.create_count == 0 and not f.http.events
        assert not f.store.approve("owner", old) and not f.store.approve("owner", new)  # local review only
        assert js("!window.previousDateApprove.isConnected")
        js("window.previousDateApprove.click();true")
        assert f.http.create_count == 0
        with f.store.read_db() as db:
            rows = [
                row[0]
                for row in db.execute(
                    "SELECT content FROM messages WHERE account_id='owner' AND role='user' ORDER BY id"
                )
            ]
            assert rows.count(CORRECTION) == 1 and not any(
                text.startswith("Actually, Friday December 4, 2026, same time") for text in rows
            )
        js("document.getElementById('studio-action-region').scrollIntoView({block:'center'});true")
        shot("02-friday-fresh-exact-review")
        report["gates"]["exact_date_repair_retired_old_review_no_effect"] = True

        click(".action-controls button.primary")
        until(lambda: f.store.task(new)["state"] == "verified", seconds=25)
        until(
            lambda: js("document.querySelector('.action-result h4')?.textContent==='Verified receipt'"),
            seconds=20,
        )
        assert f.http.create_count == 1 and len(f.http.events) == 1
        [(calendar, event_id)] = f.http.events
        remote = f.http.events[(calendar, event_id)]
        assert calendar == "primary" and remote["summary"] == FRIDAY["summary"]
        assert remote["start"] == {"dateTime": FRIDAY["start"], "timeZone": FRIDAY["timezone"]}
        assert remote["end"] == {"dateTime": FRIDAY["end"], "timeZone": FRIDAY["timezone"]}
        assert [item["email"] for item in remote["attendees"]] == FRIDAY["attendees"]
        creates = [call for call in f.http.calls if call[0] == "POST"]
        assert len(creates) == 1 and creates[0][2]["params"] == {"sendUpdates": "all"}
        assert any(call[0] == "GET" and call[1].endswith("/" + event_id) for call in f.http.calls)
        assert f.store.task(old)["state"] == "cancelled" and len(f.model.contexts) == calls
        with f.store.read_db() as db:
            assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == 2
            assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0] == 0
        js("document.getElementById('studio-action-region').scrollIntoView({block:'center'});true")
        shot("03-verified-friday-receipt")
        report["gates"]["fresh_owner_approval_one_exact_friday_fixture_effect"] = True
        report["fixture_effect"] = {
            "create_count": f.http.create_count,
            "event_count": len(f.http.events),
            "operation_methods": [call[0] for call in f.http.calls],
            "model_fixture_calls": calls,
            "old_cancelled": True,
            "raw_correction_preserved": True,
        }
        if lab.local_review_worker is not None:
            lab.local_review_worker.join(5)
            assert not lab.local_review_worker.is_alive()
        click("#leave")
        until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=6)
        report["gates"]["session_ended_worker_closed"] = True


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    source = pins()
    report = {
        "complete": False,
        "source_sha256": source,
        "spend": 0,
        "real_provider_calls": 0,
        "model_inference": False,
        "physical_listener": False,
        "gates": {},
    }
    f = LocalReviewTests()
    f.setUp()
    f.session.close()
    try:
        token = f.tokens.load("owner")
        f.now = time.time()
        f.tokens.save("owner", {**token, "expires_at": f.now + 3600})
        f.model = Model()
        f.pilot.reasoner = f.model
        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
            ) as outbound,
            room(f.pilot, None, report) as lab,
        ):
            exercise(lab, f, chrome, output, report)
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

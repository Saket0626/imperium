"""Actual Chromium: Calendar open-time conversation and expiring exact review."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot import local_review
from imperium.pilot.google import GoogleConnector
from test_pilot_local_review import LocalReviewTests
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    root = Path(__file__).resolve().parents[1]
    paths = (
        "ops/test_voice_studio_open_times_review_clock.py",
        "ops/test_voice_studio_workflow.py",
        "ops/test_voice_studio_reminders.py",
        "prototype/imperium/pilot/calendar_open_times.py",
        "prototype/imperium/pilot/work_status.py",
        "prototype/imperium/pilot/store.py",
        "prototype/imperium/pilot/local_review.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/studio_listen_state.py",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/studio.js",
        "prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/voice_lab/action-review-deadline.js",
        "prototype/imperium/pilot/voice_lab/studio-listen-panel.js",
        "prototype/imperium/pilot/voice_lab/studio.css",
    )

    def hashes():
        return {name: sha256((root / name).read_bytes()).hexdigest() for name in paths}

    frozen = hashes()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "source_sha256": frozen,
        "spend": 0,
        "real_provider_calls": 0,
        "stages": [],
        "evidence": "actual authenticated Chromium, disposable Google HTTP boundary; no live Calendar or physical hearing",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = LocalReviewTests()
    f.setUp()
    f.session.close()
    try:
        f.now = time.time()
        f.store.clock = time.time
        f.tokens.save("owner", f.tokens.load("owner") | {"expires_at": f.now + 3600})
        f.pilot.connector = lambda account: GoogleConnector(
            account, f.tokens, session=f.http, clock=time.time
        )
        f.model.plan = {
            "reply": "",
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.availability",
                    "day": {"kind": "date", "value": "2026-11-17"},
                    "start_time": "08:00",
                    "end_time": "12:00",
                    "timezone": "America/Chicago",
                },
            },
        }
        first = "Check my Calendar availability on November 17, 2026 between 8 AM and noon."
        question = "What open times did my last Calendar check show?"
        flags = {"short": False}
        original = local_review.prepare
        short_actions = []

        def prepare(session, action_id):
            if flags["short"] and action_id not in short_actions:
                expires = time.time() + 5
                with f.store.db() as db:
                    assert (
                        db.execute(
                            "UPDATE tasks SET expires=? WHERE id=? AND state='proposed'", (expires, action_id)
                        ).rowcount
                        == 1
                    )
                short_actions.append(action_id)
            return original(session, action_id)

        with (
            patch.object(local_review, "prepare", side_effect=prepare),
            room(f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-open-times-review-clock-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!document.getElementById('studio-onboarding').hidden"):
                click("#setup-skip")
            js(
                """document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.fixtureTimings=[];window.fixtureReview=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type==='reply'&&v.timing)fixtureTimings.push(v.timing);if(v.review)fixtureReview.push(v.review);}catch{}});"""
            )

            def turn(text):
                until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
                js(
                    f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")

            def proposed():
                return js(
                    "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled&&document.querySelector('.action-review-deadline')?.textContent.startsWith('Review expires in')"
                )

            turn(first)
            until(proposed, seconds=20)
            assert not f.http.calls
            screenshot("01-active-review-deadline")
            click(".action-controls button.primary")
            until(
                lambda: js("document.querySelector('.action-result h4')?.textContent==='Verified receipt'"),
                seconds=20,
            )
            before = deepcopy(f.http.calls)
            model_count = len(f.model.contexts)
            assert len([x for x in before if x[1].endswith("/freeBusy")]) == 1
            turn(question)
            until(
                lambda: js(
                    "document.getElementById('thread').textContent.includes('Open times: from 8 to 9 a.m.; from 10 AM to noon.')"
                ),
                seconds=20,
            )
            assert js(
                "document.getElementById('thread').textContent.includes('not a fresh availability check')"
            )
            assert js(
                "fixtureTimings.at(-1).work_status.resolution==='saved-open-times'&&fixtureTimings.at(-1).model_ms===0"
            )
            assert before == f.http.calls and len(f.model.contexts) == model_count and f.http.send_count == 0
            screenshot("02-conversation-verified-open-times")
            mark(
                "real-browser-reviewed-google-fixture-and-saved-open-times",
                fixture_freebusy_posts=1,
                additional_provider_calls=0,
                additional_model_calls=0,
            )
            flags["short"] = True
            turn(first)
            until(proposed, seconds=20)
            assert len(short_actions) == 1 and before == f.http.calls
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js(
                "document.querySelector('.action-controls button:last-child').focus();document.getElementById('studio-action-region').scrollIntoView({block:'center'})"
            )
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            screenshot("03-mobile-pending-review")
            until(
                lambda: js(
                    "document.querySelector('.action-review-deadline')?.textContent.startsWith('Review time ended')"
                ),
                seconds=10,
            )
            assert js(
                "(()=>{const b=[...document.querySelectorAll('.action-controls button')];return b.length===3&&b[0].disabled&&b[1].disabled&&!b[2].disabled&&document.activeElement===b[2]})()"
            )
            assert js(
                "[...document.querySelectorAll('.sr-only[role=status]')].some(e=>e.textContent.includes('This review has expired'))"
            )
            js("document.querySelector('.action-controls button.primary').click()")
            assert f.store.task(short_actions[0])["state"] == "proposed" and before == f.http.calls
            screenshot("04-mobile-expired-review")
            click(".action-controls button:last-child")
            until(
                lambda: js(
                    "document.querySelector('.action-controls button:last-child')&&!document.querySelector('.action-controls button:last-child').disabled"
                ),
                seconds=10,
            )
            assert before == f.http.calls and f.store.task(short_actions[0])["state"] not in {
                "waiting",
                "running",
                "verified",
            }
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
            assert js("!document.querySelector('.action-review-deadline')")
            mark(
                "real-deadline-expiry-disables-review-without-dispatch-focus-and-status-preserved",
                review_action_effects=0,
                mobile=390,
            )
        marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(marker) == 1 and marker[0]["verified_closed"] and marker[0]["body_state"] == "completed"
        assert hashes() == frozen
        mark("closed", complete=True, owned_browser_closed=True, source_unchanged=True)
        return report
    finally:
        f.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

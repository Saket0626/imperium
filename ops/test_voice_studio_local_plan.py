"""Actual authenticated Chrome local date checklist/plan, disposable owner only."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from imperium.pilot import studio_local_checklist as checklist
from test_pilot_studio_local_plan import StudioLocalPlanTests
from test_pilot_studio_reminder_series import FIELDS
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    "ops/test_voice_studio_local_plan.py",
    "prototype/tests/test_pilot_studio_local_plan.py",
    *[
        "prototype/imperium/pilot/" + name
        for name in (
            "studio_local_checklist.py",
            "studio_reminders.py",
            "studio_reminder_series.py",
            "studio_reminder_snooze.py",
            "store.py",
            "local_voice.py",
            "voice_conversation.py",
            "offline_owner.py",
            "voice_lab/index.html",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
        )
    ],
]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)

    def hashes():
        return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}

    frozen = hashes()
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "source_sha256": frozen,
        "evidence": "Actual authenticated Chrome Studio, synthetic owner and reviewed local records; no physical hearing or provider access",
        "stages": [],
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    def seed(offline):
        helper = StudioLocalPlanTests()
        helper.setUp()
        f = helper.owner(offline=offline)
        assert f.owner == "owner"
        label = "OFFLINE" if offline else "NORMAL"
        helper.create_checklist(f"{label} prepare report", "2026-11-16")
        helper.create_checklist(f"{label} earlier checklist entry", "2026-11-15")
        helper.create_checklist(f"{label} undated checklist entry", None)
        helper.create_checklist(f"{label} finished checklist entry", "2026-11-16", completed=True)
        helper.create_checklist(f"{label} tomorrow checklist entry", "2026-11-17")
        helper.fixture.one_time(f, "2026-11-16T10:30:00-06:00", f"{label} one-time notice")
        f.create(FIELDS | {"text": f"{label} recurring notice"})
        f.session.close()
        return helper, f, label

    fixtures = []
    try:
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
        ) as outbound:
            for offline in (False, True):
                fixtures.append(seed(offline))
            with browser(chrome, output, profile_prefix="vance-local-plan-chrome-") as (rpc, js, click, shot):
                for helper, f, label in fixtures:
                    with room(f.base.pilot) as lab:
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            ),
                            seconds=20,
                        )
                        if js("!document.getElementById('studio-onboarding').hidden"):
                            click("#setup-skip")
                        js("""el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));
                            window.planReplies=[];window.planRequests=[];
                            ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='reply')planReplies.push(v)}catch{}});
                            const old=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type==='text')planRequests.push(v)}catch{}return old.call(this,raw)};true""")

                        def markers():
                            with f.store.read_db() as db:
                                return [
                                    tuple(row)
                                    for row in db.execute(
                                        "SELECT m.event_id,m.journal_reply,t.state,t.heard,t.reply,t.action_id FROM messages m "
                                        "JOIN local_voice_turns t ON t.account_id=m.account_id AND t.event_id=m.event_id "
                                        "WHERE m.account_id='owner' AND m.role='assistant' AND m.content=? ORDER BY m.id",
                                        (checklist.CHECKLIST_HISTORY_REFERENCE,),
                                    )
                                ]

                        def turn(query, expect, absent=()):
                            before, marker_count, calls = (
                                helper.snapshot(),
                                len(markers()),
                                len(helper.fixture.calls(f)),
                            )
                            request_count = js("planRequests.length")
                            js(
                                f"el('text').value={json.dumps(query)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                            )
                            click("#send")
                            until(lambda: js(f"planRequests.length>{request_count}"), seconds=10)
                            request = js("planRequests.at(-1).request")
                            until(
                                lambda: js(
                                    f"planReplies.some(v=>v.request==={json.dumps(request)})&&!el('send').disabled"
                                ),
                                seconds=15,
                            )
                            frame = js(f"planReplies.find(v=>v.request==={json.dumps(request)})")
                            text = frame["text"]
                            assert all(value in text for value in expect), text
                            assert all(value not in text for value in absent), text
                            assert frame["timing"]["tool_state"] == "saved-local-checklist-status"
                            assert frame["timing"]["model_ms"] == 0 and frame["action_id"] is None
                            assert js(
                                f"el('thread').textContent.includes({json.dumps(expect[0])})&&!el('thread').querySelector('img,script')"
                            )
                            until(lambda: len(markers()) > marker_count, seconds=10)
                            assert markers()[-1][1:] == (1, "displayed", 0, None, None)
                            assert helper.snapshot() == before and len(helper.fixture.calls(f)) == calls
                            return text

                        result = turn(
                            "What's on my local plan today?",
                            [
                                f'"{label} prepare report"',
                                f'"{label} one-time notice"',
                                f'"{label} recurring notice"',
                                "1 open overdue and 1 open undated",
                                "1 one-time reminder; 1 recurring occurrence",
                                "not a priority decision or a connected Calendar or task check",
                            ],
                            [f"{label} finished checklist entry", f"{label} tomorrow checklist entry"],
                        )
                        assert "Monday, November 16, 2026" in result and "America/Chicago" in result
                        shot(f"{label.lower()}-local-plan")
                        turn(
                            "What's overdue on my local checklist?",
                            [f'"{label} earlier checklist entry"'],
                            [f"{label} prepare report", f"{label} finished checklist entry"],
                        )
                        if offline:
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=390,
                                height=844,
                                deviceScaleFactor=1,
                                mobile=False,
                            )
                            turn(
                                "Show my local checklist items due tomorrow",
                                [f'"{label} tomorrow checklist entry"'],
                                [f"{label} prepare report"],
                            )
                            assert js("document.documentElement.scrollWidth<=innerWidth")
                            shot("offline-dated-checklist-mobile")
                            rpc("Emulation.clearDeviceMetricsOverride")
                        click("#leave")
                        until(
                            lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=12
                        )
                    mark(label.lower() + "-verified-exact-date-plan-and-redacted-no-effect")
            assert not outbound.call_count
    finally:
        for helper, _, _ in fixtures:
            helper.doCleanups()

    marker = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
    assert len(marker) == 1 and marker[0]["verified_closed"] and marker[0]["body_state"] == "completed"
    assert frozen == hashes()
    mark("closed", complete=True, source_unchanged=True, owned_browser_closed=True, model_calls_after_seed=0)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

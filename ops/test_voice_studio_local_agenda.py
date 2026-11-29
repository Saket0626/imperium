"""Actual Chromium local reminder day/week agenda, disposable journal and clock."""

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from imperium.pilot import studio_reminders
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def epoch(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


CLOCK = epoch("2026-11-29T15:00:00Z")  # Sunday 09:00 America/Chicago
ZONE = "America/Chicago"
REMINDERS = (
    ("2026-11-29T10:30:00-06:00", "Synthetic today blue pencil"),
    ("2026-11-30T09:45:00-06:00", "Synthetic tomorrow red folder"),
    ("2026-12-02T13:15:00-06:00", "Synthetic Wednesday green lamp"),
)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual authenticated Chromium, real reviewed local reminders in disposable normal/offline owner journal",
        "model_calls": 0,
        "provider_calls": 0,
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    def model(**_context):
        report["model_calls"] += 1
        raise AssertionError("Exact local reminder agenda must not call the model")

    source_root = Path(studio_reminders.__file__).parent
    source_files = [
        source_root / name
        for name in ("studio_reminders.py", "voice_conversation.py", "offline_owner.py", "local_voice.py")
    ]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}
    mark("disposable-local-only-fixture-started", source_sha256=hashes)

    with TemporaryDirectory(prefix="vance-local-agenda-fixture-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: CLOCK)
        store.register("owner", "+13125550101", "+13125550102", "123456", ZONE, sms_provider="bandwidth")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")

        def build(*, offline=False):
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                SimpleNamespace(respond=model),
                "owner",
                allow_local_only=True,
                daily_model_calls=20,
                offline=offline,
            )
            assert pilot.connector is None and pilot.sms_adapter is None and pilot.local_token_store is None
            assert pilot.local_reminders_enabled
            return pilot

        def work_state():
            with store.read_db() as db:
                return {
                    "reminders": [
                        dict(row) for row in db.execute("SELECT * FROM studio_reminders ORDER BY action_id")
                    ],
                    "actions": [
                        dict(row) for row in db.execute("SELECT * FROM tasks WHERE kind='action' ORDER BY id")
                    ],
                    "sms_count": db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0],
                    "schedule_count": db.execute("SELECT count(*) FROM schedules").fetchone()[0],
                }

        pilot = build()
        studio_reminders.initialize(store)
        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("outbound HTTP forbidden")
                ) as outbound,
                browser(chrome, output, profile_prefix="vance-local-agenda-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                clock_script = rpc(
                    "Page.addScriptToEvaluateOnNewDocument", source=f"Date.now=()=>{int(CLOCK * 1000)};"
                )

                def enter(lab):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=25,
                    )
                    if js("!document.getElementById('studio-onboarding').hidden"):
                        click("#setup-skip")
                    assert js("Date.now()") == int(CLOCK * 1000)
                    js("""document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));
                    window.agendaReplies=[];window.agendaReviews=[];
                    ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='reply')agendaReplies.push(v);if(v.type==='local-review')agendaReviews.push(v);}catch{}});""")
                    until(
                        lambda: js(
                            "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                        ),
                        seconds=25,
                    )

                def turn(text):
                    before = js("agendaReplies.length")
                    js(
                        f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                    click("#send")
                    until(
                        lambda: js(
                            f"agendaReplies.length>{before}&&!document.getElementById('send').disabled"
                        ),
                        seconds=20,
                    )
                    return js("agendaReplies.at(-1)")

                def leave():
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        ),
                        seconds=15,
                    )

                def create(at, literal):
                    before = work_state()
                    reply = turn(
                        f"Create local reminder at {at} in {ZONE} with exact text " + json.dumps(literal)
                    )
                    until(
                        lambda: js(
                            "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                        ),
                        seconds=20,
                    )
                    review = js("agendaReviews.at(-1).review")
                    assert review["arguments"] == {"at": at, "text": literal}
                    action = review["action_id"]
                    assert store.task(action)["state"] == "proposed"
                    assert work_state()["reminders"] == before["reminders"]
                    assert (
                        reply["timing"]["planning_path"] == "exact-owner-local-reminder-form"
                        and reply["timing"]["model_ms"] == 0
                    )
                    click(".action-controls button.primary")
                    until(
                        lambda: js(
                            "document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"
                        ),
                        seconds=20,
                    )
                    saved = next(row for row in work_state()["reminders"] if row["action_id"] == action)
                    assert saved["state"] == "scheduled" and saved["due_at"] == epoch(at)
                    assert (
                        store.task(action)["state"] == "verified"
                        and store.task(action)["result"]["verified"] is True
                    )
                    return action

                def query(text, selected, date):
                    before = work_state()
                    frame = turn(text)
                    reply = frame["text"]
                    assert frame["timing"]["tool_state"] == "saved-local-reminder-status"
                    assert (
                        frame["timing"]["local_reminder_status"] is True
                        and frame["timing"].get("model_ms", 0) == 0
                    )
                    assert frame["action_id"] is None
                    assert (
                        date in reply
                        and "local reminder" in reply.lower()
                        and "connected calendar" in reply.lower()
                    )
                    assert "external task" in reply.lower() and "1 active" in reply.lower()
                    for index, (_, literal) in enumerate(REMINDERS):
                        assert (literal in reply) is (index == selected)
                    clock = ("10:30 AM CST", "9:45 AM CST", "1:15 PM CST")[selected]
                    assert f"Original due: {date} at {clock}" in reply
                    assert work_state() == before
                    assert not report["model_calls"] and not outbound.call_count
                    return reply

                def week_query(text, selected, endpoints):
                    before = work_state()
                    frame = turn(text)
                    reply = frame["text"]
                    # Preserve any actual mismatch from the disposable fixture
                    # before assertion/strict browser cleanup.
                    report.setdefault("weekly_attempts", []).append({"query": text, "reply": reply})
                    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
                    assert frame["timing"]["tool_state"] == "saved-local-reminder-status"
                    assert frame["timing"].get("model_ms", 0) == 0 and frame["action_id"] is None
                    assert endpoints + " (inclusive)" in reply, reply
                    assert f"{len(selected)} active local reminder" in reply
                    assert "connected calendar" in reply and "external tasks" in reply
                    for index, (_, literal) in enumerate(REMINDERS):
                        assert (literal in reply) is (index in selected)
                    assert work_state() == before and not report["model_calls"] and not outbound.call_count
                    return reply

                with room(pilot) as lab:
                    enter(lab)
                    actions = [create(at, literal) for at, literal in REMINDERS]
                    state = work_state()
                    assert len(state["reminders"]) == len(state["actions"]) == 3
                    assert state["sms_count"] == state["schedule_count"] == 0
                    mark("three-actual-local-reviewed-reminders-saved", reviewed_schedules=3)
                    replies = [
                        query("What local reminders do I have today?", 0, "Sunday, November 29, 2026"),
                        query("Show my local reminders tomorrow", 1, "Monday, November 30, 2026"),
                        query("Show my local reminders for 2026-12-02", 2, "Wednesday, December 2, 2026"),
                    ]
                    assert work_state() == state
                    mark("normal-exact-local-day-agenda-no-work-mutation", normal_replies=replies)
                    weekly = [
                        week_query(
                            "What local reminders do I have this week?",
                            {0},
                            "Monday, November 23, 2026 through Sunday, November 29, 2026",
                        ),
                        week_query(
                            "Show my local agenda next week",
                            {1, 2},
                            "Monday, November 30, 2026 through Sunday, December 6, 2026",
                        ),
                        week_query(
                            "Show my local reminders in the next 7 days",
                            {0, 1, 2},
                            "Sunday, November 29, 2026 through Saturday, December 5, 2026",
                        ),
                    ]
                    mark("normal-week-and-rolling-local-date-ranges", normal_weekly_replies=weekly)
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("document.getElementById('thread').lastElementChild?.scrollIntoView({block:'center'})")
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    screenshot("local-agenda-mobile")
                    rpc("Emulation.clearDeviceMetricsOverride")
                    turn("Company on habitat")
                    private = turn("What local reminders do I have today?")["text"]
                    assert not any(literal in private for _, literal in REMINDERS)
                    assert "reminder" in private.lower() and work_state() == state
                    private_week = turn("Show my local agenda next week")["text"]
                    assert not any(literal in private_week for _, literal in REMINDERS)
                    turn("Company off")
                    mark(
                        "private-session-does-not-disclose-reminders",
                        private_reply=private,
                        mobile_no_overflow=True,
                    )
                    leave()

                offline = build(offline=True)
                try:
                    with room(offline) as lab:
                        enter(lab)
                        offline_replies = [
                            query("What’s on my local agenda today?", 0, "Sunday, November 29, 2026"),
                            query("Show my local reminders tomorrow", 1, "Monday, November 30, 2026"),
                            week_query(
                                "Show my local reminders in the next seven days",
                                {0, 1, 2},
                                "Sunday, November 29, 2026 through Saturday, December 5, 2026",
                            ),
                        ]
                        assert work_state() == state and all(
                            store.task(action)["state"] == "verified" for action in actions
                        )
                        leave()
                        mark("offline-rejoin-same-saved-local-agenda", offline_replies=offline_replies)
                finally:
                    offline.close()
                assert report["model_calls"] == 0 and outbound.call_count == 0
                assert work_state() == state
                rpc("Page.removeScriptToEvaluateOnNewDocument", identifier=clock_script["identifier"])
        finally:
            pilot.close()
    markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
    assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
    if markers[0]["mechanism"] == "windows-child-job":
        assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
    assert hashes == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}
    mark(
        "closed", complete=True, strict_browser_closed=True, source_unchanged=True, final_reviewed_schedules=3
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

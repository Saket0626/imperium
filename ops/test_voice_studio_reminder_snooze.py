"""Real Chromium local reminder snooze/rejoin/monitor boundary, fixtures only."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from test_voice_studio_reminders import Model, room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_reminder_monitor import ReminderMonitor
from imperium.pilot import studio_reminders


BODY = "Check the practice telescope <literal>."


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    partial = {"complete": False, "external_dispatches": 0, "spend": 0}

    def mark(**fields):
        partial.update(fields)
        (output / "partial-report.json").write_text(json.dumps(partial, indent=2), encoding="utf-8")

    # The exact review and each authoritative journal/UI transition remain
    # the same; allow a bounded local refresh window on a loaded host.
    def wait(check):
        return until(check, seconds=30)

    with TemporaryDirectory(prefix="vance-snooze-chromium-") as folder:
        now = [float(int(time.time()))]
        store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: now[0])
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        model = Model()
        pilot = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", daily_model_calls=20, allow_local_only=True
        )
        monitor = ReminderMonitor(Path(store.path), "owner")

        def saved(action):
            with store.read_db() as db:
                row = db.execute("SELECT * FROM studio_reminders WHERE action_id=?", (action,)).fetchone()
                return dict(row) if row else None

        def snooze(action):
            with store.read_db() as db:
                row = db.execute(
                    "SELECT * FROM studio_reminder_snoozes WHERE action_id=?", (action,)
                ).fetchone()
                return dict(row) if row else None

        def events(action, state):
            with store.read_db() as db:
                return db.execute(
                    "SELECT COUNT(*) FROM activity WHERE task_id=? AND event=?",
                    (action, "studio-reminder-" + state),
                ).fetchone()[0]

        def enter(lab, rpc, js, click):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            wait(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                )
            )
            click("#setup-skip")
            wait(lambda: js("!document.getElementById('studio-reminders-panel').hidden"))
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
            )

        def send_text(js, click, text):
            wait(lambda: js("!document.getElementById('send').disabled"))
            js(f"document.getElementById('text').value={json.dumps(text)}")
            click("#send")

        def leave(js, click):
            wait(lambda: js("!document.getElementById('leave').disabled"))
            click("#leave")
            wait(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))

        def click_exact(js, area, label):
            found = wait(
                lambda: js(
                    "(()=>{const b=[...document.querySelectorAll("
                    + json.dumps(area + " button")
                    + ")].find(e=>e.textContent==="
                    + json.dumps(label)
                    + "&&!e.disabled);if(!b)return false;b.click();return true;})()"
                )
            )
            assert found, (area, label)

        try:
            with patch(
                "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
            ) as outbound:
                with (
                    room(pilot) as lab,
                    browser(chrome, output, profile_prefix="vance-snooze-chrome-") as (
                        rpc,
                        js,
                        click,
                        screenshot,
                    ),
                ):
                    enter(lab, rpc, js, click)
                    due = now[0] + 60
                    at = datetime.fromtimestamp(due, timezone.utc).isoformat()
                    model.plan = {
                        "reply": "",
                        "action": {"name": "reminder.create", "arguments": {"at": at, "text": BODY}},
                    }
                    send_text(js, click, f'Remind me at {at} with exact reminder text "{BODY}".')
                    try:
                        wait(
                            lambda: js(
                                "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                            )
                        )
                    except TimeoutError:
                        screenshot("reminder-review-timeout")
                        mark(
                            review_timeout=True,
                            review_panel_visible=js(
                                "!document.getElementById('studio-action-region').hidden"
                            ),
                        )
                        raise
                    action = js(
                        "document.getElementById('studio-action-region').innerText.match(/Action ID: ([a-f0-9]{32})/)[1]"
                    )
                    assert saved(action) is None
                    mark(exact_review_before_save=True)
                    click(".action-controls button.primary")
                    wait(
                        lambda: js(
                            "document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"
                        )
                    )
                    now[0] = due + 1
                    wait(lambda: js("document.getElementById('studio-reminder-due').children.length===1"))
                    exact_row = saved(action)
                    exact_task = store.task(action)
                    assert exact_row["state"] == "due" and events(action, "due") == 1
                    click_exact(js, "#studio-reminder-due", "Snooze 10 min")
                    wait(lambda: snooze(action) is not None)
                    wait(lambda: js("document.getElementById('studio-reminder-due').children.length===0"))
                    first = snooze(action)
                    assert first["revision"] == 1 and first["resume_at"] == now[0] + 600
                    assert saved(action) == exact_row and store.task(action) == exact_task
                    assert monitor.poll(now=now[0]) == "idle"
                    click("#studio-reminder-manage")
                    wait(
                        lambda: js(
                            "document.getElementById('studio-reminder-saved').innerText.includes('Snoozed')"
                        )
                    )
                    screenshot("snoozed-exact-local-notice")
                    leave(js, click)
                    mark(first_exact_snooze_and_monitor_idle=True, first_body_completed=True)

                # A separate real browser/Studio join must not repost the
                # occurrence or silently restore hidden text in Company.
                # This fixture advances its injected journal clock by 600s;
                # the ordinary 180s room would expire before the simulated
                # resume. Use the existing supported 1800s session limit.
                with (
                    room(pilot, lifetime=1800) as lab,
                    browser(chrome, output, profile_prefix="vance-snooze-chrome-") as (
                        rpc,
                        js,
                        click,
                        screenshot,
                    ),
                ):
                    enter(lab, rpc, js, click)
                    with store.read_db() as db:
                        session_expiry = db.execute(
                            "SELECT expires FROM local_voice_sessions WHERE id=?", (lab.session.id,)
                        ).fetchone()[0]
                    assert session_expiry > first["resume_at"]
                    mark(second_session_expiry=session_expiry, exact_resume_at=first["resume_at"])
                    assert js("document.getElementById('studio-reminder-due').children.length===0")
                    assert monitor.poll(now=now[0]) == "idle"
                    click("#studio-reminder-manage")
                    wait(
                        lambda: js(
                            "document.getElementById('studio-reminder-saved').innerText.includes('Snoozed')"
                        )
                    )
                    mark(rejoin_snooze_preserved=True)
                    send_text(js, click, "Company on habitat")
                    wait(lambda: js("document.getElementById('studio-reminders-panel').hidden"))
                    assert js(
                        f"!document.getElementById('studio-reminders-panel').textContent.includes({json.dumps(BODY)})"
                    )
                    assert monitor.poll(now=now[0]) == "idle"
                    mark(private_context_hidden=True)
                    send_text(js, click, "Company off")
                    wait(lambda: js("!document.getElementById('studio-reminders-panel').hidden"))
                    now[0] = first["resume_at"]
                    assert lab.session._active_session() is not None

                    def exact_host_projection():
                        projection = studio_reminders.projection(lab.session)
                        return bool(
                            projection is not None
                            and projection["notifications"] is not None
                            and len(projection["notifications"]) == 1
                            and projection["notifications"][0]["action_id"] == action
                        )

                    wait(exact_host_projection)
                    mark(host_projection_at_exact_resume=True, active_session_at_resume=True)
                    wait(lambda: js("document.getElementById('studio-reminder-due').children.length===1"))
                    assert events(action, "due") == 1 and monitor.poll(now=now[0]) == "ready"
                    screenshot("same-notice-resurfaces")
                    mark(same_occurrence_resurfaced=True)
                    click_exact(js, "#studio-reminder-due", "Snooze 1 hour")
                    wait(lambda: snooze(action)["revision"] == 2)
                    wait(lambda: js("document.getElementById('studio-reminder-due').children.length===0"))
                    assert snooze(action)["resume_at"] == now[0] + 3600
                    assert saved(action) == exact_row and store.task(action) == exact_task
                    click("#studio-reminder-manage")
                    wait(
                        lambda: js(
                            "document.getElementById('studio-reminder-saved').innerText.includes('Snoozed')"
                        )
                    )
                    click_exact(js, "#studio-reminder-saved", "Mark read")
                    wait(lambda: saved(action)["state"] == "acknowledged")
                    assert monitor.poll(now=now[0]) == "idle"
                    assert events(action, "snoozed") == 2 and events(action, "acknowledged") == 1
                    screenshot("marked-read-while-snoozed")
                    leave(js, click)
                    mark(second_exact_snooze_and_read=True, second_body_completed=True)
                assert outbound.call_count == 0
            with store.read_db() as db:
                assert db.execute("SELECT COUNT(*) FROM studio_reminders").fetchone()[0] == 1
                assert db.execute("SELECT COUNT(*) FROM studio_reminder_snoozes").fetchone()[0] == 1
                assert db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0] == 0
                assert (
                    db.execute(
                        "SELECT COUNT(*) FROM tasks WHERE kind IN ('sms','reminder','briefing')"
                    ).fetchone()[0]
                    == 0
                )
        finally:
            pilot.close()
    markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
    assert len(markers) == 2 and all(
        marker.get("verified_closed") is True and marker.get("body_state") == "completed"
        for marker in markers
    ), markers
    for marker in markers:
        if marker.get("mechanism") == "windows-child-job":
            assert marker["after"]["active"] == 0 and marker["root_wait"] == 0, marker
    mark(complete=True, owned_browser_closures=2)
    report = {
        "evidence": "real Chromium, loopback WebSocket, disposable reviewed local journal and readonly monitor",
        "local_reminder_actions": 1,
        "due_occurrences": 1,
        "exact_snooze_controls": 2,
        "private_context_hidden": True,
        "rejoin_snooze_preserved": True,
        "read_acknowledgments": 1,
        "external_dispatches": 0,
        "spend": 0,
        "physical_listener": False,
        "owned_browser_closures": 2,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    run(options.chrome, options.output)

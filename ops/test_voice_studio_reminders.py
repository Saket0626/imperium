"""Real Chromium reminder workflow, disposable owner-local mode only.

The reasoner's proposal is a fixture; the exact owner time binding, browser
review, scoped executor, scheduler, policy gates and persisted reminders are
production. The fixture clock advances to due times; no carrier, external
provider, audible notification, or actual owner data is used.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from websockets.sync.server import serve

from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store, encode
from imperium.pilot.studio_owner import build_owner_pilot


class Model:
    plan = None

    def respond(self, **_context):
        assert self.plan is not None
        return self.plan, {"total_tokens": 12}


@contextmanager
def room(pilot, *, lifetime=180):
    lab = BrowserVoiceLab(pilot, "owner", port=0, lifetime=lifetime, local_reviews=True)
    with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield lab
        finally:
            lab.idle.wait(5)
            if lab.local_review_worker:
                lab.local_review_worker.join(5)
            server.shutdown()
            thread.join(3)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="vance-reminder-fixture-") as folder:
        now = [time.time()]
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
        assert pilot.connector is None and pilot.sms_adapter is None and pilot.local_reminders_enabled

        def preference(**updates):
            current = store.account("owner")["preferences"]
            with store.db() as db:
                db.execute("UPDATE accounts SET preferences=? WHERE id='owner'", (encode(current | updates),))

        def saved(action):
            with store.read_db() as db:
                row = db.execute("SELECT * FROM studio_reminders WHERE action_id=?", (action,)).fetchone()
                return dict(row) if row else None

        def event_count(action, state):
            with store.read_db() as db:
                return db.execute(
                    "SELECT COUNT(*) FROM activity WHERE task_id=? AND event=?",
                    (action, "studio-reminder-" + state),
                ).fetchone()[0]

        try:
            # Fail if any code unexpectedly uses a network provider.
            with patch(
                "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
            ) as outbound:
                with room(pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        )
                    )
                    click("#setup-skip")
                    until(lambda: js("!document.getElementById('studio-reminders-panel').hidden"))
                    assert js(
                        "document.getElementById('studio-execution').innerText.includes('No external execution')"
                    )
                    assert js(
                        "document.getElementById('studio-execution').innerText.includes('Exact in-app review available')"
                    )
                    js(
                        "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
                    )

                    def type_turn(text):
                        js(f"document.getElementById('text').value={json.dumps(text)}")
                        click("#send")

                    def propose(text, due):
                        at = datetime.fromtimestamp(due, timezone.utc).isoformat()
                        # Intentionally propose a different model date: the
                        # exact authenticated ISO text must remain authority.
                        model.plan = {
                            "reply": "",
                            "action": {
                                "name": "reminder.create",
                                "arguments": {"at": "2099-01-01T00:00:00Z", "text": text},
                            },
                        }
                        type_turn(f'Remind me at {at} with exact reminder text "{text}".')
                        until(
                            lambda: js(
                                "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                            )
                        )
                        payload = js(
                            "Object.fromEntries(Array.from(document.querySelectorAll('.action-payload > div'),e=>[e.querySelector('dt').textContent,e.querySelector('dd').textContent]))"
                        )
                        assert payload["text"] == text, payload
                        assert datetime.fromisoformat(payload["at"]).timestamp() == due, payload
                        action = js(
                            "document.getElementById('studio-action-region').innerText.match(/Action ID: ([a-f0-9]{32})/)[1]"
                        )
                        assert saved(action) is None
                        click(".action-controls button.primary")
                        until(
                            lambda: js(
                                "document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"
                            ),
                            seconds=15,
                        )
                        assert saved(action)["state"] == "scheduled"
                        assert js(
                            "document.querySelector('.action-result p')?.textContent.includes('No text or call is scheduled.')"
                        )
                        return action

                    due = int(now[0]) + 60
                    secret_text = "Take the practice notebook <literal>."
                    action = propose(secret_text, due)
                    click("#studio-reminder-manage")
                    until(
                        lambda: js(
                            f"document.getElementById('studio-reminder-saved').textContent.includes({json.dumps(secret_text)})"
                        )
                    )
                    assert js(
                        "document.querySelector('#studio-reminder-saved [data-state=scheduled]')!==null"
                    )
                    screenshot("local-schedule-saved")

                    preference(quiet_start="00:00", quiet_end="00:00")
                    now[0] = due + 1
                    time.sleep(1.5)  # Actual independent host poll; no chat input.
                    assert saved(action)["state"] == "scheduled"
                    assert js("document.getElementById('studio-reminder-due').children.length===0")
                    preference(quiet_start=None, quiet_end=None)
                    until(
                        lambda: js(
                            f"document.getElementById('studio-reminder-due').textContent.includes({json.dumps(secret_text)})"
                        )
                    )
                    assert saved(action)["state"] == "due" and event_count(action, "due") == 1
                    until(
                        lambda: js("document.querySelector('#studio-reminder-saved [data-state=due]')!==null")
                    )
                    assert js(
                        "document.querySelector('#studio-reminder-saved [data-state=scheduled]')===null"
                    )
                    js("document.getElementById('studio-reminders-panel').scrollIntoView({block:'center'})")
                    screenshot("due-visual-only")

                    # Switch into Company: neither due nor explicit history
                    # may retain private normal-mode reminder text.
                    type_turn("Company on habitat")
                    until(lambda: js("document.getElementById('studio-reminders-panel').hidden"))
                    assert js(
                        f"!document.getElementById('studio-reminders-panel').textContent.includes({json.dumps(secret_text)})"
                    )
                    type_turn("Company off")
                    until(
                        lambda: js(
                            f"!document.getElementById('studio-reminders-panel').hidden&&document.getElementById('studio-reminder-due').textContent.includes({json.dumps(secret_text)})"
                        )
                    )
                    assert event_count(action, "due") == 1
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        )
                    )

                # Rejoin the same durable owner account, independently of the
                # old browser/action review. One due occurrence persists.
                with room(pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        )
                    )
                    click("#setup-skip")
                    until(
                        lambda: js(
                            f"document.getElementById('studio-reminder-due').textContent.includes({json.dumps(secret_text)})"
                        )
                    )
                    assert event_count(action, "due") == 1
                    js(
                        "Array.from(document.querySelectorAll('#studio-reminder-due button')).find(b=>b.textContent==='Mark read').click()"
                    )
                    until(
                        lambda: js(
                            "document.getElementById('studio-reminder-status').textContent==='Marked read.'"
                        )
                    )
                    assert (
                        saved(action)["state"] == "acknowledged" and event_count(action, "acknowledged") == 1
                    )
                    assert js("document.getElementById('studio-reminder-due').children.length===0")
                    click("#studio-reminder-manage")
                    until(
                        lambda: js(
                            "document.querySelector('#studio-reminder-saved [data-state=acknowledged]')!==null"
                        )
                    )
                    screenshot("read-after-rejoin")
                    js(
                        "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
                    )
                    cancelled = propose("This later reminder is no longer needed.", int(now[0]) + 120)
                    until(
                        lambda: js(
                            f"Boolean(document.querySelector('#studio-reminder-saved li[data-action-id=\"{cancelled}\"] [data-state=scheduled]'))"
                        )
                    )
                    js(
                        f"Array.from(document.querySelectorAll('#studio-reminder-saved li[data-action-id=\"{cancelled}\"] button')).find(b=>b.textContent==='Cancel reminder').click()"
                    )
                    until(
                        lambda: js(
                            "document.getElementById('studio-reminder-status').textContent==='Local reminder cancelled.'"
                        )
                    )
                    assert (
                        saved(cancelled)["state"] == "cancelled" and event_count(cancelled, "cancelled") == 1
                    )
                    assert event_count(cancelled, "due") == 0
                    screenshot("cancelled-reminder")
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        )
                    )
                with store.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0] == 0
                    assert (
                        db.execute(
                            "SELECT COUNT(*) FROM tasks WHERE kind IN ('sms','reminder','briefing')"
                        ).fetchone()[0]
                        == 0
                    )
                    assert db.execute("SELECT COUNT(*) FROM studio_reminders").fetchone()[0] == 2
                assert not outbound.called
                print(
                    "Real Studio reminder passed: owner-only offline review, exact time binding, quiet suppression, independent due, private scope retirement, normal restore + rejoin, one ack, exact cancel, zero carrier/provider effects."
                )
        finally:
            pilot.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.out)

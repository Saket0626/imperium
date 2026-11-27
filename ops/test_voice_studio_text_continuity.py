"""Real Chromium text-only follow-up and display boundaries in a disposable room."""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot


FIRST = "Zoë 🚀 chose a blue telescope."
FOLLOW = "The color I mentioned was blue."
HIDDEN = "This answer was present in a hidden thread."
STOPPED = "This answer was stopped before its render frame."
ALTERED = "This exact answer should never be replaced."
REMINDER = "Check the telescope lens"


class Model:
    """Assert the actual model-context projection, not a canned runtime response."""

    def __init__(self):
        self.calls = []
        self.at = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(microsecond=0).isoformat()

    def respond(self, **context):
        history = context["history"]
        self.calls.append(history)
        question = history[-1]["content"]
        if question == f'Remind me at {self.at} with exact reminder text "{REMINDER}".':
            return {
                "reply": "",
                "action": {"name": "reminder.create", "arguments": {"at": self.at, "text": REMINDER}},
            }, {"total_tokens": 1}
        if question == "Which color did you choose?":
            assert any(row["role"] == "assistant" and row["content"] == FIRST for row in history)
            reply = FOLLOW
        elif question == "Choose a telescope color.":
            reply = FIRST
        else:
            reply = {
                "Answer while the thread is hidden.": HIDDEN,
                "Answer before I stop you.": STOPPED,
                "Give an exact answer.": ALTERED,
            }[question]
        return {"reply": reply, "action": None}, {"total_tokens": 1}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="vance-text-continuity-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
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

        def persisted():
            return [row["content"] for row in store.history("owner") if row["role"] == "assistant"]

        def turns():
            with store.read_db() as db:
                return [
                    tuple(row)
                    for row in db.execute(
                        "SELECT state,heard FROM local_voice_turns ORDER BY created,generation"
                    )
                ]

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
                js(
                    "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
                )

                def ask(text):
                    js(f"document.getElementById('text').value={json.dumps(text)}")
                    click("#send")

                def shown(text):
                    return js(
                        f"[...document.querySelectorAll('#thread .entry')].some(e=>e.textContent==={json.dumps('VANCE · text only: ' + text)})"
                    )

                def wait_render_frames():
                    js(
                        "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))"
                    )

                ask("Choose a telescope color.")
                until(lambda: shown(FIRST))
                until(lambda: persisted() == [FIRST])
                ask("Which color did you choose?")
                until(lambda: shown(FOLLOW))
                until(lambda: persisted() == [FIRST, FOLLOW])
                assert turns() == [("displayed", 0), ("displayed", 0)]
                screenshot("visible-follow-up")

                # A real visibility gate, not a simulated speech completion.
                js("document.getElementById('thread').hidden=true")
                ask("Answer while the thread is hidden.")
                until(lambda: shown(HIDDEN))
                wait_render_frames()
                js("document.getElementById('thread').hidden=false")
                assert persisted() == [FIRST, FOLLOW]

                def observe_reply(expression):
                    js(
                        """window.fixtureObserver = new MutationObserver(()=>{
                        const last=document.querySelector('#thread .entry:last-child');
                        if(!last?.textContent.startsWith('VANCE · text only:'))return;
                        if(last===window.fixtureLast)return;
                        window.fixtureObserver.disconnect();
                        """
                        + expression
                        + """
                    });
                    window.fixtureLast=document.querySelector('#thread .entry:last-child');
                    window.fixtureObserver.observe(document.getElementById('thread'),{childList:true});"""
                    )

                observe_reply("document.getElementById('stop').click();window.fixtureStopped=true;")
                ask("Answer before I stop you.")
                until(lambda: js("window.fixtureStopped===true"))
                wait_render_frames()
                assert persisted() == [FIRST, FOLLOW]

                observe_reply("last.textContent='Altered before rendering';window.fixtureChanged=true;")
                ask("Give an exact answer.")
                until(lambda: js("window.fixtureChanged===true"))
                wait_render_frames()
                assert persisted() == [FIRST, FOLLOW]

                # An actual consequential local proposal must remain in its
                # separate explicit review path, not a display receipt.
                ask(f'Remind me at {model.at} with exact reminder text "{REMINDER}".')
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    )
                )
                wait_render_frames()
                assert persisted() == [FIRST, FOLLOW]
                with store.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == 1
                    assert db.execute("SELECT COUNT(*) FROM studio_reminders").fetchone()[0] == 0
                    assert db.execute(
                        "SELECT state,heard FROM local_voice_turns WHERE action_id IS NOT NULL"
                    ).fetchone()[:] == ("ready", 0)

            assert persisted() == [FIRST, FOLLOW]
            assert turns() == [
                ("displayed", 0),
                ("displayed", 0),
                ("interrupted", 0),
                ("interrupted", 0),
                ("interrupted", 0),
                ("interrupted", 0),
            ]
            assert outbound.call_count == 0
        with store.read_db() as db:
            assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == 1
            assert db.execute("SELECT COUNT(*) FROM studio_reminders").fetchone()[0] == 0
            assert (
                db.execute(
                    "SELECT COUNT(*) FROM local_voice_turns WHERE reply IS NOT NULL OR heard!=0"
                ).fetchone()[0]
                == 0
            )

    report = {
        "evidence": "real headless Chromium, loopback WebSocket, disposable SQLite, fixture reasoner",
        "visible_exact_full_replies": 2,
        "follow_up_context_matches": 1,
        "hidden_interrupted_or_altered_replies_not_saved": 3,
        "heard_receipts": 0,
        "review_only_action_proposals": 1,
        "external_actions": 0,
        "provider_calls": 0,
        "spend": 0,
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

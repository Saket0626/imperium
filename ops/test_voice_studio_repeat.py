"""Real Chromium, exact text-only repeat control in disposable owner rooms.

Only inference is a fixture. The actual Studio page, browser controller,
authenticated WebSocket, display receipt and SQLite journal are production.
No provider access, microphone, synthesized sound or owner data is used.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot


QUESTION = "What do you think of a copper telescope mount?"
ANSWER = "Zoë chose the copper telescope mount. It's sturdy. ✨"
ORIGINAL = "VANCE · text only: " + ANSWER
REPEATED = "VANCE · repeated text: " + ANSWER
UNAVAILABLE = "I don't have a completed conversation reply to repeat here."
JOURNALS = (
    "local_voice_turns",
    "messages",
    "tasks",
    "normal_turns",
    "activity",
    "usage",
    "studio_reminders",
)


class Model:
    def __init__(self):
        self.calls = []

    def respond(self, **context):
        self.calls.append(context["history"])
        assert context["history"][-1]["content"] == QUESTION, "repeat must never invoke inference"
        return {"reply": ANSWER, "action": None}, {"total_tokens": 1}


def snapshot(store):
    with store.read_db() as db:
        return {
            table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
            for table in JOURNALS
        }


def displayed(store):
    with store.read_db() as db:
        return [
            tuple(row)
            for row in db.execute("SELECT state,heard FROM local_voice_turns ORDER BY created,generation")
        ] == [("displayed", 0)] and [
            tuple(row)
            for row in db.execute(
                "SELECT content,journal_reply FROM messages WHERE role='assistant' ORDER BY id"
            )
        ] == [(ANSWER, 0)]


def run_mode(mode, rpc, js, click, screenshot):
    with TemporaryDirectory(prefix=f"vance-repeat-{mode}-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        model = Model()
        pilot = build_owner_pilot(
            {"state_directory": folder},
            store,
            model,
            "owner",
            daily_model_calls=20,
            allow_local_only=True,
            offline=mode == "offline",
        )

        def connect(lab):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                )
            )
            click("#setup-skip")
            js("""document.getElementById('speak').checked=false;
                 document.getElementById('speak').dispatchEvent(new Event('change'));
                 window.fixtureMediaCalls=0;
                 speechSynthesis.speak=()=>{window.fixtureMediaCalls++;throw new Error('Unexpected synthesis');};
                 if(navigator.mediaDevices)navigator.mediaDevices.getUserMedia=()=>{
                   window.fixtureMediaCalls++;return Promise.reject(new Error('Unexpected microphone'));
                 };""")
            until(lambda: js("!document.getElementById('send').disabled"))
            if mode == "offline":
                until(
                    lambda: js(
                        "document.getElementById('studio-account-note').textContent.includes('offline')"
                    )
                )

        def ask(text):
            until(lambda: js("!document.getElementById('send').disabled"))
            js(f"document.getElementById('text').value={json.dumps(text)}")
            click("#send")

        def exact_count(text):
            return js(
                f"[...document.querySelectorAll('#thread .entry')].filter(e=>e.textContent==={json.dumps(text)}).length"
            )

        def status(text):
            return js(f"document.getElementById('status').textContent==={json.dumps(text)}")

        def rendered():
            js(
                "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))"
            )

        def no_work(prior):
            assert len(model.calls) == 1
            assert snapshot(store) == prior, "repeat or denial changed durable journal"
            assert not js("Boolean(document.querySelector('.action-controls button.primary'))")
            assert js("window.fixtureMediaCalls===0&&!speechSynthesis.speaking")
            assert not prior["tasks"] and not prior["studio_reminders"]

        def leave():
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))

        with room(pilot) as lab:
            connect(lab)
            ask(QUESTION)
            until(lambda: exact_count(ORIGINAL) == 1)
            until(lambda: displayed(store))
            prior = snapshot(store)
            no_work(prior)

            for index, phrase in enumerate(("Repeat that", "Could you say that again, please?"), 1):
                ask(phrase)
                until(lambda: exact_count(REPEATED) == index)
                assert exact_count(ORIGINAL) == 1
                assert status("Repeated reply shown as text.")
                rendered()
                no_work(prior)
                assert js("JSON.parse(document.getElementById('metrics').textContent).at(-1).model_ms===0")
            # The second replay also proves the first full display receipt was
            # accepted by the host, not just a speculative browser echo.
            screenshot(f"{mode}-exact-repeated-text")

            click("#stop")
            until(lambda: status("Paused. Pending work has not been cancelled."))
            ask("Repeat that")
            until(lambda: status(UNAVAILABLE))
            rendered()
            assert exact_count(REPEATED) == 2
            no_work(prior)
            screenshot(f"{mode}-repeat-retired-after-stop")
            leave()

        # Same journal, entirely new authenticated room. Retired content
        # must not be recovered from durable history after a new handshake.
        assert snapshot(store) == prior
        with room(pilot) as fresh:
            connect(fresh)
            ask("Say that again")
            until(lambda: status(UNAVAILABLE))
            rendered()
            assert exact_count(ORIGINAL) == exact_count(REPEATED) == 0
            assert not js(f"document.getElementById('thread').textContent.includes({json.dumps(ANSWER)})")
            no_work(prior)
            screenshot(f"{mode}-fresh-session-no-repeat-recovery")
            leave()
        assert snapshot(store) == prior

        return {
            "mode": mode,
            "model_calls": len(model.calls),
            "ordinary_displayed_turns": 1,
            "exact_repeat_displays": 2,
            "new_journal_turns_from_repeat": 0,
            "stop_denied": True,
            "fresh_session_denied": True,
            "heard_receipts": 0,
            "work_actions": 0,
            "media_calls": 0,
        }


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    with patch("requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")) as outbound:
        with browser(chrome, output, profile_prefix="vance-repeat-chrome-") as (rpc, js, click, screenshot):
            results = [run_mode(mode, rpc, js, click, screenshot) for mode in ("normal", "offline")]
        assert outbound.call_count == 0
    report = {
        "evidence": "real headless Chromium, authenticated loopback WebSocket, disposable SQLite, fixture reasoner",
        "modes": results,
        "durable_source_preserved": True,
        "provider_calls": 0,
        "external_actions": 0,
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

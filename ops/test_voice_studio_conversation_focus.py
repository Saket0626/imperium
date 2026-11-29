"""Owned Chromium fresh focus with real local journal and captured model inputs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_local_voice import Model
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

OLD = "What can I learn from an antique observatory?"
OLD_REPLY = "A brass telescope makes a memorable subject."
NEW = "Tell me about ceramic sculpture."
NEW_REPLY = "Ceramics use shaped clay and heat."
FOLLOW = "What about its texture?"
OFFLINE = "What is your take on a garden?"
ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "ops/test_voice_studio_conversation_focus.py",
    *(
        "prototype/imperium/pilot/" + name
        for name in (
            "studio_conversation_focus.py",
            "local_voice.py",
            "store.py",
            "presence.py",
            "offline_owner.py",
            "calendar_plan.py",
            "revisions.py",
            "contacts.py",
            "work_status.py",
            "studio_tasks_draft.py",
            "voice_lab/index.html",
            "voice_lab/conversation-focus-panel.js",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
        )
    ),
)


def hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "stages": [],
        "source_sha256": hashes(),
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    try:
        with TemporaryDirectory(prefix="vance-focus-fixture-") as directory:
            store = Store(Path(directory) / "pilot.sqlite3", clock=time.time)
            store.register(
                "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1")
            store.remember(
                "owner", "saved interest", "Independent fixture fact", "explicit-fixture", owner_explicit=True
            )
            model = Model()
            normal = build_owner_pilot(
                {"state_directory": directory},
                store,
                model,
                "owner",
                allow_local_only=True,
                daily_model_calls=30,
            )
            offline = build_owner_pilot(
                {"state_directory": directory},
                store,
                model,
                "owner",
                allow_local_only=True,
                offline=True,
                daily_model_calls=30,
            )
            future = store.enqueue(
                "owner",
                "action",
                {"name": "calendar.create", "arguments": {}},
                "future-independent-fixture",
                due=time.time() + 3600,
            )

            def read(sql, args=()):
                with store.read_db() as db:
                    return [tuple(r) for r in db.execute(sql, args)]

            try:
                with (
                    patch("requests.Session.send", side_effect=AssertionError("unexpected HTTP")) as outbound,
                    browser(chrome, output, profile_prefix="vance-fresh-focus-chrome-") as (
                        rpc,
                        js,
                        click,
                        shot,
                    ),
                ):

                    def enter(lab):
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            ),
                            seconds=20,
                        )
                        if js("!el('studio-onboarding').hidden"):
                            click("#setup-skip")
                        js(
                            "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.focusFrames=[];ws.addEventListener('message',e=>{try{let v=JSON.parse(e.data);if(v.type.startsWith('studio-conversation-focus'))focusFrames.push(v)}catch{}});el('studio-conversation-focus').closest('details').open=true;true"
                        )
                        until(
                            lambda: js(
                                "!el('studio-conversation-focus').hidden&&!el('studio-conversation-focus-open').disabled"
                            ),
                            seconds=15,
                        )
                        assert js("focusFrames.length===0")

                    def turn(text, answer):
                        model.plan = {"reply": answer, "action": None}
                        js(
                            f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                        )
                        click("#send")
                        until(lambda: js("!pending&&!el('send').disabled"), seconds=20)
                        until(
                            lambda: bool(
                                read(
                                    "SELECT t.event_id FROM local_voice_turns t JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.event_id AND m.role='user' WHERE m.content=? AND t.state='displayed'",
                                    (text,),
                                )
                            ),
                            seconds=15,
                        )
                        return read(
                            "SELECT event_id FROM messages WHERE account_id='owner' AND content=? AND role='user'",
                            (text,),
                        )[-1][0]

                    def preview():
                        count = js("focusFrames.length")
                        click("#studio-conversation-focus-open")
                        until(lambda: js(f"focusFrames.length>{count}"), seconds=10)
                        review = js("focusFrames.at(-1).review")
                        assert (
                            review
                            and review["work_unchanged"]
                            and review["previous_dialogue_retained"]
                            and review["saved_facts_retained"]
                        )
                        until(lambda: js("!el('studio-conversation-focus-confirm').disabled"), seconds=8)
                        return review

                    def start():
                        click("#studio-conversation-focus-confirm")
                        until(
                            lambda: js(
                                "el('studio-conversation-focus-status').textContent.startsWith('Fresh conversation started.')"
                            ),
                            seconds=10,
                        )
                        assert js("!el('thread').textContent&&reply===''&&presentedReply===null")

                    def leave():
                        click("#leave")
                        until(
                            lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=10
                        )

                    with room(normal) as lab:
                        enter(lab)
                        old = turn(OLD, OLD_REPLY)
                        baseline = (
                            len(model.contexts),
                            store.task(future),
                            read("SELECT * FROM messages"),
                            read("SELECT * FROM memories"),
                            read("SELECT * FROM usage"),
                        )
                        js("el('text').value='An unsent draft';true")
                        review = preview()
                        assert OLD not in json.dumps(review) and OLD_REPLY not in json.dumps(review)
                        shot("01-fresh-focus-review")
                        click("#studio-conversation-focus-cancel")
                        js(
                            f"send({{type:'studio-conversation-focus-confirm',request:'{'a' * 24}',scope:{review['scope']},generation:{review['generation']},token:{json.dumps(review['token'])},confirmed:true}});true"
                        )
                        until(lambda: js("focusFrames.at(-1)?.result?.status==='unavailable'"), seconds=10)
                        assert read("SELECT serial FROM normal_conversation_focus") == []
                        preview()
                        start()
                        assert js("el('text').value==='An unsent draft'")
                        assert baseline == (
                            len(model.contexts),
                            store.task(future),
                            read("SELECT * FROM messages"),
                            read("SELECT * FROM memories"),
                            read("SELECT * FROM usage"),
                        )
                        assert read("SELECT serial FROM normal_conversation_focus") == [(1,)]
                        mark("review-cancel-replay-and-explicit-confirm-no-journal-or-work-change")
                        click("#studio-recent-dialogue-open")
                        until(
                            lambda: js(
                                "el('studio-recent-dialogue-status').textContent.includes('partial view')"
                            ),
                            seconds=10,
                        )
                        assert js(
                            f"el('studio-recent-dialogue-rows').textContent.includes({json.dumps(OLD)})"
                        )
                        click("#studio-recent-dialogue-close")
                        new = turn(NEW, NEW_REPLY)
                        assert OLD not in json.dumps(
                            model.contexts[-1]["history"]
                        ) and OLD_REPLY not in json.dumps(model.contexts[-1]["history"])
                        assert "Independent fixture fact" in json.dumps(model.contexts[-1]["memories"])
                        turn(FOLLOW, "Surface texture varies with technique.")
                        history = json.dumps(model.contexts[-1]["history"])
                        assert (
                            NEW in history
                            and NEW_REPLY in history
                            and OLD not in history
                            and OLD_REPLY not in history
                        )
                        assert read(
                            "SELECT serial FROM normal_conversation_focus_turns WHERE event_id=?", (old,)
                        ) == [(0,)]
                        assert read(
                            "SELECT serial FROM normal_conversation_focus_turns WHERE event_id=?", (new,)
                        ) == [(1,)]
                        mark("ordinary-followup-isolated-but-saved-dialogue-inspectable")
                        leave()
                    with room(offline) as lab:
                        enter(lab)
                        turn(OFFLINE, "Gardens bring many textures and colors together.")
                        preview()
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            mobile=False,
                            deviceScaleFactor=1,
                        )
                        js("el('studio-conversation-focus-confirm').scrollIntoView({block:'center'});true")
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        shot("02-mobile-fresh-focus")
                        start()
                        turn("What do you know about astronomy?", "Astronomy studies objects beyond Earth.")
                        assert OFFLINE not in json.dumps(model.contexts[-1]["history"])
                        assert read("SELECT serial FROM normal_conversation_focus") == [(2,)]
                        mark("offline-focus-persistent-and-responsive")
                        leave()
                    assert not outbound.called and store.task(future)["state"] == "waiting"
                    assert store.memories("owner")[0]["content"] == "Independent fixture fact"
            finally:
                normal.close()
                offline.close()
        markers = [json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["after"]["active"] == 0
        assert hashes() == report["source_sha256"]
        mark("strict-browser-closure", complete=True, strict_browser_closed=True, sources_unchanged=True)
    except BaseException as exc:
        import traceback

        report["failure"] = type(exc).__name__
        report["failure_location"] = traceback.format_exc(limit=5)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        raise
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))

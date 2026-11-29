"""Owned Chromium named conversation lanes with real local journal and captured model inputs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import threading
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
    "ops/test_voice_studio_conversation_lanes.py",
    *(
        "prototype/imperium/pilot/" + name
        for name in (
            "studio_conversation_focus.py",
            "studio_conversation_lanes.py",
            "studio_state.py",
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
            "voice_lab/conversation-lanes-panel.js",
            "voice_lab/conversation-lane-badge.js",
            "voice_lab/studio.css",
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
        with TemporaryDirectory(prefix="vance-lanes-fixture-") as directory:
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
                    browser(chrome, output, profile_prefix="vance-lanes-chrome-") as (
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
                            "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.focusFrames=[];ws.addEventListener('message',e=>{try{let v=JSON.parse(e.data);if(v.type.startsWith('studio-conversation-'))focusFrames.push(v)}catch{}});el('studio-conversation-focus').closest('details').open=false;true"
                        )
                        until(
                            lambda: js(
                                "!el('studio-conversation-lanes').hidden&&!el('studio-conversation-lanes-open').disabled"
                            ),
                            seconds=15,
                        )
                        assert js("focusFrames.length===0")

                    def badge(label):
                        until(
                            lambda: js(
                                f"!el('studio-current-lane').hidden&&el('studio-current-lane').textContent==={json.dumps(label)}"
                            ),
                            seconds=12,
                        )

                    def turn(text, answer, *, hold_badge=None):
                        model.plan = {"reply": answer, "action": None}
                        js(
                            f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                        )
                        if hold_badge:
                            original = model.respond
                            entered, release = threading.Event(), threading.Event()

                            def hold(**context):
                                entered.set()
                                if not release.wait(10):
                                    raise AssertionError("fixture model release expired")
                                return original(**context)

                            try:
                                with patch.object(model, "respond", side_effect=hold):
                                    click("#send")
                                    assert entered.wait(10)
                                    until(
                                        lambda: js(
                                            "!el('studio-current-lane').hidden&&el('studio-current-lane').disabled"
                                        ),
                                        seconds=8,
                                    )
                                    badge(hold_badge)
                                    release.set()
                                    until(lambda: js("!pending&&!el('send').disabled"), seconds=20)
                            finally:
                                release.set()
                        else:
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

                    def lane_preview(lane):
                        base = "studio-conversation-lanes-"
                        until(lambda: js(f"!el('{base}open').disabled"), seconds=10)
                        until(
                            lambda: js(
                                "!el('studio-current-lane').hidden&&!el('studio-current-lane').disabled"
                            ),
                            seconds=10,
                        )
                        click("#studio-current-lane")
                        assert js("el('studio-conversation-lanes').closest('details').open")
                        until(
                            lambda: js(
                                f"!!el('{base}list')&&!!el('{base + lane}')&&!el('{base + lane}').disabled"
                            ),
                            seconds=10,
                        )
                        click("#" + base + lane)
                        until(lambda: js(f"!!el('{base}confirm')&&!el('{base}confirm').disabled"), seconds=10)
                        return js(
                            "focusFrames.filter(v=>v.type==='studio-conversation-lanes-preview').at(-1).review"
                        )

                    def switch(lane):
                        review = lane_preview(lane)
                        assert review["to_lane"] == lane and review["work_unchanged"] is True
                        click("#studio-conversation-lanes-confirm")
                        until(
                            lambda: js(
                                f"el('studio-conversation-lanes-status').textContent.startsWith('{lane.title()} is now selected.')"
                            ),
                            seconds=10,
                        )
                        assert js("!el('thread').textContent&&reply===''&&presentedReply===null")
                        badge(
                            f"{lane.title()} · Offline"
                            if review["offline_current_session_only"]
                            else f"Lane · {lane.title()}"
                        )
                        return review

                    def history():
                        return json.dumps(model.contexts[-1]["history"])

                    def marked(event):
                        return read(
                            "SELECT presentation FROM normal_conversation_lane_dialogue WHERE event_id=?",
                            (event,),
                        )

                    with room(normal, lifetime=600) as lab:
                        enter(lab)
                        badge("General · Choose lane")
                        assert js("!el('studio-conversation-lanes').closest('details').open")
                        legacy = turn(OLD, OLD_REPLY)
                        review = lane_preview("work")
                        assert review["from_generation"] == 0 and review["to_generation"] == 1
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            mobile=False,
                            deviceScaleFactor=1,
                        )
                        js("el('studio-conversation-lanes-confirm').scrollIntoView({block:'center'});true")
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        shot("01-mobile-reviewed-work-lane")
                        rpc("Emulation.clearDeviceMetricsOverride")
                        click("#studio-conversation-lanes-cancel")
                        js(
                            f"send({{type:'studio-conversation-lanes-confirm',request:'{'a' * 24}',scope:{review['scope']},generation:{review['generation']},token:{json.dumps(review['token'])},confirmed:true}});true"
                        )
                        until(
                            lambda: js(
                                "focusFrames.filter(v=>v.type==='studio-conversation-lanes-result').at(-1)?.result?.status==='unavailable'"
                            ),
                            seconds=10,
                        )
                        assert not read("SELECT * FROM normal_conversation_lanes")
                        switch("work")
                        work_text, work_reply = (
                            "The project is called Juniper.",
                            "Juniper is the project name.",
                        )
                        work = turn(work_text, work_reply, hold_badge="Lane · Work")
                        assert (
                            OLD not in history()
                            and OLD_REPLY not in history()
                            and marked(work) == [("displayed",)]
                        )
                        assert marked(legacy) == []
                        assert "Independent fixture fact" in json.dumps(model.contexts[-1]["memories"])
                        mark("first-reviewed-admission-no-legacy-import-cancel-replay-mobile")
                        switch("personal")
                        personal_text, personal_reply = (
                            "My tabletop game is called Marigold.",
                            "Marigold is the game name.",
                        )
                        personal = turn(personal_text, personal_reply)
                        assert (
                            work_text not in history()
                            and work_reply not in history()
                            and marked(personal) == [("displayed",)]
                        )
                        switch("work")
                        turn("What topic did we discuss in this lane?", "The project named Juniper.")
                        assert (
                            work_text in history()
                            and work_reply in history()
                            and personal_text not in history()
                            and personal_reply not in history()
                        )
                        js("el('studio-current-lane').scrollIntoView({block:'center'});true")
                        shot("02-work-lane-context-return")
                        mark("work-personal-roundtrip-positive-ordinary-recall-only")
                        preview()
                        start()
                        badge("Lane · Work")
                        turn("A new topic in Work.", "We can begin anew.")
                        assert work_text not in history() and personal_text not in history()
                        assert read("SELECT generation FROM normal_conversation_lanes WHERE lane='work'") == [
                            (2,)
                        ]
                        switch("personal")
                        turn("What did we discuss here?", "The Marigold game.")
                        assert (
                            personal_text in history()
                            and personal_reply in history()
                            and work_text not in history()
                        )
                        assert store.task(future)["state"] == "waiting"
                        mark("fresh-work-generation-preserves-personal-and-pending-work")
                        for command, private in (("Company on workshop", True), ("Company off", False)):
                            js(
                                f"el('text').value={json.dumps(command)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                            )
                            click("#send")
                            until(
                                lambda: js(
                                    f"studioCompanyActive==={str(private).lower()}&&!el('send').disabled"
                                ),
                                seconds=12,
                            )
                            if private:
                                assert js(
                                    "el('studio-current-lane').hidden&&!el('studio-current-lane').textContent"
                                )
                            else:
                                badge("Lane · Personal")
                        mark("badge-direct-navigation-persists-busy-rejoin-private-clear")
                        leave()
                        assert js("el('studio-current-lane').hidden&&!el('studio-current-lane').textContent")
                    with room(offline, lifetime=600) as lab:
                        enter(lab)
                        badge("Personal · Offline")
                        switch("work")
                        turn(OFFLINE, "Gardens bring many textures together.")
                        assert work_text not in history() and personal_text not in history()
                        switch("personal")
                        event = turn(
                            "Can you recall the earlier discussion?", "I have no saved conversation here."
                        )
                        assert (
                            OFFLINE not in history()
                            and personal_text not in history()
                            and work_text not in history()
                        )
                        assert not marked(event)
                        mark("offline-separate-current-focus-no-prior-lane-import")
                        badge("Personal · Offline")
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            mobile=False,
                            deviceScaleFactor=1,
                        )
                        js("el('studio-current-lane').scrollIntoView({block:'center'});true")
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        shot("03-offline-current-lane-mobile")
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

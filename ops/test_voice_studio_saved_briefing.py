"""Actual owner Studio saved-briefing inspection; disposable engine/fixture data."""

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from imperium.pilot import studio_saved_briefing as saved
from imperium.pilot.studio_owner import build_owner_pilot
import test_pilot_briefing_schedule_status as fixture
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    evidence = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "provider_calls": 0,
        "evidence": "actual authenticated Chromium, actual briefing engine and synthetic provider fixtures",
    }

    def mark(stage, **details):
        evidence["stages"].append(stage)
        evidence.update(details)
        (output / "report.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")

    src = Path(saved.__file__).parent
    files = [
        src / name
        for name in (
            "studio_saved_briefing.py",
            "local_voice.py",
            "voice_lab/saved-briefing-panel.js",
            "voice_lab/index.html",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
        )
    ]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    mark("armed", source_sha256=hashes)
    f = fixture.BriefingScheduleStatusTests()
    f.setUp()
    old, current = "Earlier synthetic meeting", "Latest synthetic <img src=x> workshop"
    try:
        old_task = f.fixture.saved_briefing("earlier-briefing", old)
        f.fixture.now += 1
        task = f.fixture.saved_briefing("current-briefing", current)
        baseline_model = len(f.fixture.model.contexts)
        baseline_connector = list(f.fixture.connector.calls)
        baseline_sends = len(f.fixture.sends)
        f.session.close()

        def work():
            with f.store.read_db() as db:
                return (
                    [
                        dict(r)
                        for r in db.execute(
                            "SELECT * FROM tasks WHERE kind IN ('briefing','action','sms') ORDER BY id"
                        )
                    ],
                    [dict(r) for r in db.execute("SELECT * FROM schedules ORDER BY id")],
                )

        def journal():
            with f.store.read_db() as db:
                return tuple(
                    db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                    for table in ("messages", "tasks", "activity", "memories", "schedules")
                )

        baseline_work = work()
        with (
            patch("requests.Session.send", side_effect=AssertionError("outbound HTTP forbidden")) as outbound,
            browser(chrome, output, profile_prefix="vance-saved-briefing-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):
            root = "document.getElementById('studio-saved-briefing-control')"
            region = "document.getElementById('studio-saved-briefing-body')"

            def enter(lab, *, offline=False):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                    ),
                    seconds=25,
                )
                if js("!document.getElementById('studio-onboarding').hidden"):
                    click("#setup-skip")
                js("""document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));
                    window.savedRequests=[];window.savedResponses=[];
                    ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='studio-saved-briefing')savedResponses.push(v);}catch{}});
                    const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type==='studio-saved-briefing')savedRequests.push(v);}catch{}return original.call(this,data);};""")
                until(
                    lambda: js(
                        "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                    ),
                    seconds=25,
                )
                assert js(f"{region}.hidden&&savedRequests.length===0")
                if offline:
                    assert js(f"{root}.hidden")
                else:
                    until(
                        lambda: js(
                            f"!{root}.hidden&&!document.getElementById('studio-saved-briefing-open').disabled"
                        ),
                        seconds=20,
                    )

            def inspect(expect=True):
                click('[data-workspace-destination="activity"]')
                count = js("savedResponses.length")
                before = journal()
                click("#studio-saved-briefing-open")
                until(lambda: js(f"savedResponses.length>{count}"))
                frame = js("savedResponses.at(-1)")
                assert frame["request"] == js("savedRequests.at(-1).request")
                if expect:
                    until(lambda: js(f"{region}.textContent.includes({json.dumps(current)})"))
                    assert old not in frame["view"]["content"] and current in frame["view"]["content"]
                    assert frame["view"]["coverage"][0]["coverage"] == "selected calendar"
                    assert frame["view"]["display_ms"] == 30000
                    assert js(
                        f"{region}.textContent.includes('Source retrieved')&&{region}.textContent.includes('No live refresh, provider query or delivery confirmation')&&!{region}.querySelector('img,script,a')"
                    )
                    assert task not in json.dumps(frame["view"]) and old_task not in json.dumps(frame["view"])
                else:
                    assert frame["view"] is None
                    until(
                        lambda: js(
                            f"{region}.hidden&&{root}.textContent.includes('No current saved briefing could be verified')"
                        )
                    )
                assert journal() == before
                return frame

            def leave():
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=20,
                )

            def turn(text):
                js(
                    f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")
                until(lambda: js("!document.getElementById('send').disabled"), seconds=20)

            with room(f.pilot) as lab:
                enter(lab)
                exact = inspect()
                assert js("savedRequests.length===1") and work() == baseline_work
                js(
                    "document.getElementById('text').value='Existing unsent composer';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                )
                click("#studio-saved-briefing-refresh")
                until(lambda: js("savedResponses.length===2"))
                assert js(
                    "savedResponses[0].request!==savedResponses[1].request&&document.getElementById('text').value==='Existing unsent composer'"
                )
                js(f"{root}.scrollIntoView({{block:'center',behavior:'instant'}})")
                screenshot("saved-briefing-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js(f"{root}.scrollIntoView({{block:'start',behavior:'instant'}})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("saved-briefing-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                mark(
                    "explicit-newest-exact-saved-content-coverage-and-no-mutation",
                    generation=exact["view"]["generated_at"],
                    coverage=exact["view"]["coverage"],
                    mobile_no_overflow=True,
                )
                old_frame = js("savedResponses.at(-1)")
                js(
                    "Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
                )
                until(lambda: js(f"{region}.hidden&&{region}.children.length===0"))
                js(
                    f"window.VanceStudio.onMessage({json.dumps(old_frame)});Object.defineProperty(document,'hidden',{{value:false,configurable:true}});document.dispatchEvent(new Event('visibilitychange'))"
                )
                assert js(f"{region}.hidden&&{region}.children.length===0")
                until(
                    lambda: js(
                        f"!{root}.hidden&&!document.getElementById('studio-saved-briefing-open').disabled"
                    )
                )
                inspect()
                turn("Company on habitat")
                until(lambda: js(f"{root}.hidden&&{region}.hidden&&{region}.children.length===0"), seconds=20)
                js(f"window.VanceStudio.onMessage({json.dumps(old_frame)})")
                assert js(f"{region}.hidden&&{region}.children.length===0")
                turn("Company off")
                until(
                    lambda: js(
                        f"!{root}.hidden&&!document.getElementById('studio-saved-briefing-open').disabled"
                    ),
                    seconds=20,
                )
                mark("hidden-and-private-retire-stale-response-no-copy")
                leave()

            offline = build_owner_pilot(
                {"state_directory": f.fixture.temp.name},
                f.store,
                SimpleNamespace(
                    respond=lambda **_: (_ for _ in ()).throw(AssertionError("unexpected model"))
                ),
                "owner",
                allow_local_only=True,
                daily_model_calls=20,
                offline=True,
            )
            try:
                with room(offline) as lab:
                    enter(lab, offline=True)
                    assert js("savedRequests.length===0")
                    leave()
            finally:
                offline.close()
            mark("offline-rejoin-excludes-saved-connected-briefing")
            # Retire the newest exact message while the older verified fixture
            # remains current. This must not silently fall back to that older run.
            with f.store.db() as db:
                db.execute("DELETE FROM messages WHERE event_id=? AND role='assistant'", (task,))
            with room(f.pilot) as lab:
                enter(lab)
                inspect(expect=False)
                leave()
            mark("newest-erased-older-not-exposed")
            assert not outbound.call_count and list(f.fixture.connector.calls) == baseline_connector
            assert len(f.fixture.model.contexts) == baseline_model and len(f.fixture.sends) == baseline_sends
            assert work() == baseline_work
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
        if markers[0]["mechanism"] == "windows-child-job":
            assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
        assert hashes == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        mark(
            "closed",
            complete=True,
            source_unchanged=True,
            strict_browser_closed=True,
            model_calls_after_setup=0,
            provider_calls_after_setup=0,
            carrier_calls_after_setup=0,
            work_unchanged=True,
        )
        return evidence
    finally:
        f.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

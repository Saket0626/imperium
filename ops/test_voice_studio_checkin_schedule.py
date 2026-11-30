"""Actual local Studio planning and exact synthetic-route check-in consent."""

import argparse
from contextlib import contextmanager
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from websockets.sync.server import serve

from imperium.pilot import company_controls as company
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from imperium.pilot.studio_checkin_schedule import RouteAdmission
from test_pilot_offline_owner import LocalModel
from test_voice_studio_company_word_game import crew_room
from test_voice_studio_first_turn import setup
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
HOST_ERRORS = []

def trace_host(frame,event,arg):
    if frame.f_code.co_filename.endswith("local_voice.py") and event == "exception":
        HOST_ERRORS.append((frame.f_lineno,arg[0].__name__))
    return trace_host if frame.f_code.co_filename.endswith("local_voice.py") else None
OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaCheckinPlan={in:[],out:[],states:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='studio-state')qaCheckinPlan.states++;if(v.type==='studio-checkin-schedule-result')qaCheckinPlan.in.push(v);});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='studio-checkin-schedule')qaCheckinPlan.out.push(v);}return super.send(data);}};})()"""


@contextmanager
def room(pilot, admission=None):
    lab = BrowserVoiceLab(
        pilot, "owner", port=0, lifetime=180, local_reviews=True, checkin_schedule_admission=admission
    )
    def handler(connection):
        import sys
        sys.settrace(trace_host)
        try:
            lab.handle(connection)
        finally:
            sys.settrace(None)

    with serve(handler, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield lab
        finally:
            if lab.connection is not None:
                lab.connection.close()
            assert lab.idle.wait(10)
            server.shutdown()
            worker.join(5)
            assert not worker.is_alive()


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / v
        for v in (
            "studio_checkin_schedule.py",
            "company_controls.py",
            "local_voice.py",
            "voice_lab/checkin_schedule_panel.js",
            "voice_lab/voice.js",
            "voice_lab/index.html",
            "voice_lab/studio.css",
        )
    ]
    hashes = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
    report = {"complete": False, "spend": 0, "stages": [], "source_sha256": hashes}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    def rows(store):
        with store.read_db() as db:
            return [tuple(r) for r in db.execute("SELECT kind,state FROM tasks ORDER BY created,id")]

    def settings(store):
        return company.settings(store, "owner", "habitat")

    def journal(store):
        with store.read_db() as db:
            return "\n".join(db.iterdump())

    with TemporaryDirectory(prefix="vance-checkin-plan-") as folder:
        directory = Path(folder)
        (directory / "normal").mkdir()
        (directory / "offline").mkdir()
        store, model, pilot = setup(directory / "normal")
        offline_store, offline_model, offline = setup(directory / "offline", offline=True)
        store.set_preferences("owner", {"quiet_start": "17:00", "quiet_end": "19:00"})
        route = store.account("owner")
        admission = RouteAdmission(
            "owner",
            route["epoch"],
            "+13125550101",
            "+13125550102",
            "bandwidth",
            "123456",
            str(Path(store.path).resolve()),
        )
        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("external provider forbidden")
                ) as outbound,
                browser(chrome, output, profile_prefix="vance-checkin-plan-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

                def connect(lab):
                    rpc("Page.navigate", url="about:blank")
                    until(lambda: js("location.href==='about:blank'"))
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    try:
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof el==='function'"
                            ),
                            seconds=25,
                        )
                    except TimeoutError:
                        mark("connection-diagnostic", header=js("document.getElementById('studio-header-state')?.textContent||''"), session_established=lab.session is not None, cleanup=lab.cleanup_stats, host_errors=HOST_ERRORS[-15:])
                        raise
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js(
                        "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-checkin-plan-panel').closest('details').open=true"
                    )
                    until(lambda: js("!el('send').disabled"))

                def refresh():
                    states = js("qaCheckinPlan.states")
                    js("studioRefresh();studioRefresh()")
                    until(lambda: js(f"qaCheckinPlan.states>={states + 2}"))

                def turn(lab, text):
                    until(lambda: js("!el('send').disabled"))
                    js(
                        f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                    click("#send")
                    until(
                        lambda: (
                            lab.session is not None and not lab.session.busy and lab.session.reply is None
                        ),
                        seconds=20,
                    )
                    until(lambda: js("!el('send').disabled"))

                    # A click can return before the asynchronous turn begins. Wait for
                    # its actual displayed receipt, including persisted assistant text,
                    # before taking any unchanged-journal baseline.
                    def displayed():
                        with lab.pilot.store.read_db() as db:
                            return db.execute(
                                "SELECT 1 FROM local_voice_turns v JOIN messages m "
                                "ON m.account_id=v.account_id AND m.event_id=v.event_id "
                                "JOIN messages a ON a.account_id=v.account_id AND "
                                "a.event_id=v.event_id AND a.role='assistant' "
                                "WHERE v.session_id=? AND m.role='user' AND m.content=? "
                                "AND v.state='displayed'", (lab.session.id, text)
                            ).fetchone() is not None

                    until(displayed, seconds=20)
                    refresh()

                def field(id, value):
                    js(
                        f"{{const e=el('studio-checkin-plan-{id}');e.value={json.dumps(value)};e.dispatchEvent(new Event('change',{{bubbles:true}}));}}"
                    )

                def plan(cadence="weekly", time="18:00", day="0"):
                    js("el('studio-checkin-plan-panel').closest('details').open=true")
                    until(
                        lambda: js(
                            "!el('studio-checkin-plan-panel').hidden&&!el('studio-checkin-plan-cadence').disabled"
                        )
                    )
                    field("cadence", cadence)
                    field("time", time)
                    if cadence == "weekly":
                        field("day", day)
                    assert js("el('studio-checkin-plan-timezone').value==='America/Chicago'")
                    click("#studio-checkin-plan-preview")
                    until(
                        lambda: js(
                            "qaCheckinPlan.in.at(-1)?.result?.status==='preview'&&!el('studio-checkin-plan-review').hidden"
                        )
                    )
                    return js("qaCheckinPlan.in.at(-1)")

                def consent():
                    click("#studio-checkin-plan-consent")
                    assert js("!el('studio-checkin-plan-apply').disabled")

                def hidden():
                    return js(
                        "el('studio-checkin-plan-panel').hidden&&el('studio-checkin-plan-review').hidden&&el('studio-checkin-plan-apply').disabled&&!el('studio-checkin-plan-sample').textContent"
                    )

                def leave():
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                    assert hidden()

                def raw_confirm(preview, request="a" * 24):
                    frame = {
                        "type": "studio-checkin-schedule",
                        "operation": "confirm",
                        "request": request,
                        "scope": preview["scope"],
                        "generation": preview["generation"],
                        "token": preview["result"]["token"],
                        "confirmed": True,
                    }
                    js(f"ws.send(JSON.stringify({json.dumps(frame)}))")
                    until(lambda: js(f"qaCheckinPlan.in.at(-1).request==={json.dumps(request)}"))
                    return js("qaCheckinPlan.in.at(-1).result.status")

                with room(pilot) as lab:
                    connect(lab)
                    assert hidden()
                    turn(lab, "Company on habitat")
                    before = journal(store)
                    result = plan()
                    observation = {
                        "reason": result["result"]["plan"]["reason"],
                        "token_absent": result["result"]["token"] is None,
                        "cadence": settings(store)["cadence"],
                        "journal_unchanged": journal(store) == before,
                    }
                    if observation != {
                        "reason": "no-studio-admission",
                        "token_absent": True,
                        "cadence": "off",
                        "journal_unchanged": True,
                    }:
                        now_dump = journal(store)

                        def changed_tables(a, b):
                            return dict(
                                Counter(
                                    line.split(" VALUES", 1)[0]
                                    if line.startswith("INSERT INTO ")
                                    else "schema-or-other"
                                    for line in set(a.splitlines()) - set(b.splitlines())
                                )
                            )

                        mark(
                            "unexpected-preview-baseline",
                            observation=observation,
                            removed=changed_tables(before, now_dump),
                            added=changed_tables(now_dump, before),
                        )
                    assert (
                        result["result"]["plan"]["reason"] == "no-studio-admission"
                        and result["result"]["token"] is None
                        and settings(store)["cadence"] == "off"
                        and journal(store) == before
                    )
                    assert js(
                        "el('studio-checkin-plan-apply').hidden&&el('studio-checkin-plan-notice').textContent.includes('Preview only')&&el('studio-checkin-plan-rule').textContent.includes('Blocked by quiet hours')"
                    )
                    assert raw_confirm(result) == "unavailable" and journal(store) == before
                    js("el('studio-checkin-plan-panel').scrollIntoView({block:'center'})")
                    screenshot("checkin-plan-preview-only")
                    leave()
                    mark("production-preview-only-no-admission-no-consent-or-work")

                with room(pilot, admission) as lab:
                    connect(lab)
                    before = journal(store)
                    p = plan()
                    assert (
                        p["result"]["plan"]["eligible"] and p["result"]["token"] and journal(store) == before
                    )
                    assert js(
                        "el('studio-checkin-plan-apply').disabled&&!el('studio-checkin-plan-consent').checked"
                    )
                    click("#studio-checkin-plan-cancel")
                    until(lambda: js("qaCheckinPlan.in.at(-1).result.status==='cancelled'"))
                    assert raw_confirm(p, "b" * 24) == "unavailable" and journal(store) == before
                    p = plan()
                    consent()
                    js("el('studio-checkin-plan-review').scrollIntoView({block:'center'})")
                    screenshot("checkin-exact-fixture-consent-desktop")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=320,
                        height=568,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("el('studio-checkin-plan-apply').scrollIntoView({block:'center'})")
                    assert js(
                        "document.documentElement.scrollWidth<=innerWidth&&el('studio-checkin-plan-apply').getBoundingClientRect().height>=44"
                    )
                    screenshot("checkin-exact-fixture-consent-mobile")
                    rpc("Emulation.clearDeviceMetricsOverride")
                    click("#studio-checkin-plan-apply")
                    until(lambda: settings(store)["cadence"] == "weekly")
                    until(lambda: js("qaCheckinPlan.in.at(-1)?.result?.status==='saved'"))
                    value = settings(store)
                    assert (value["local_time"], value["timezone"], value["weekday"]) == (
                        "18:00",
                        "America/Chicago",
                        0,
                    )
                    assert rows(store) == [("company_checkin_schedule", "verified")]
                    until(
                        lambda: js(
                            "el('studio-quiet-hours-schedule').textContent.includes('weekly on Monday at 18:00')"
                        )
                    )
                    assert raw_confirm(p, "c" * 24) == "unavailable" and rows(store) == [
                        ("company_checkin_schedule", "verified")
                    ]
                    mark("fixture-confirm-exact-weekly-consent-cancel-replay-mobile-no-sms")

                    plan("daily", "20:00")
                    consent()
                    store.set_preferences("owner", {"quiet_start": "19:00", "quiet_end": "21:00"})
                    click("#studio-checkin-plan-apply")
                    until(lambda: js("qaCheckinPlan.in.at(-1).result.status==='changed'"))
                    assert settings(store)["anchor"] == value["anchor"]
                    plan("daily", "20:00")
                    consent()
                    click("#studio-checkin-plan-apply")
                    until(lambda: settings(store)["cadence"] == "daily")
                    until(lambda: js("qaCheckinPlan.in.at(-1).result.status==='saved'"))
                    assert rows(store) == [
                        ("company_checkin_schedule", "verified"),
                        ("company_checkin_schedule", "verified"),
                    ]
                    # Existing native-route consent must not be converted silently.
                    with store.db() as db:
                        company.configure_db(
                            store,
                            db,
                            "owner",
                            "habitat",
                            company.parse(
                                "Company check-ins daily at 19:00 America/Chicago", "America/Chicago"
                            ),
                            source="synthetic-native",
                            messages_binding={"fixture": "native"},
                        )
                    refresh()
                    native = plan()
                    assert (
                        native["result"]["plan"]["reason"] == "native-route"
                        and native["result"]["token"] is None
                        and js("el('studio-checkin-plan-apply').hidden")
                    )
                    assert not any(kind == "sms" for kind, _ in rows(store))
                    click("#priority")
                    until(hidden)
                    turn(lab, "Resume company")
                    assert js("el('studio-checkin-plan-review').hidden")
                    turn(lab, "Company on drycrew")
                    assert hidden()
                    turn(lab, "Company on habitat")
                    leave()
                    mark("fixture-reschedule-quiet-cas-native-route-refuse-priority-scope")

                with room(offline, admission) as lab:
                    connect(lab)
                    turn(lab, "Company on habitat")
                    assert hidden() and settings(offline_store)["cadence"] == "off"
                    leave()
                    mark("offline-owner-even-admission-excluded")

                with room(pilot, admission) as lab:
                    connect(lab)
                    p = plan()
                    assert p["result"]["plan"]["reason"] == "native-route"
                    with store.db() as db:
                        db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
                    js("studioRefresh()")
                    until(hidden, seconds=20)
                    if js("el('studio-header-state').textContent!=='Session ended'"):
                        leave()
                    mark("actual-revoke-clears-saved-plan")

                with TemporaryDirectory(prefix="vance-checkin-crew-") as crew_folder:
                    s = Store(Path(crew_folder) / "pilot.sqlite3", clock=time.time)
                    s.register_local("crew-checkin-fixture", "America/Chicago")
                    cm = LocalModel()
                    crew = Pilot(s, reasoner=cm, sms_adapter=None, daily_model_calls=0)
                    try:
                        with crew_room(crew, "crew-checkin-fixture") as lab:
                            try:
                                connect(lab)
                                turn(lab, "Company on personal")
                                assert hidden()
                                leave()
                            finally:
                                rpc("Page.navigate", url="about:blank")
                                assert lab.idle.wait(10)
                        assert not cm.calls
                    finally:
                        crew.close()
                    mark("separate-crew-excluded")
                assert outbound.call_count == 0 and not model.calls and not offline_model.calls
            markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
            assert (
                len(markers) == 1
                and markers[0]["verified_closed"]
                and markers[0]["body_state"] == "completed"
            )
            assert hashes == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
            mark(
                "closed",
                complete=True,
                provider_calls=0,
                model_calls=0,
                sms_tasks=0,
                browser_closed=True,
                source_pin_unchanged=True,
            )
            return report
        finally:
            pilot.close()
            offline.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))

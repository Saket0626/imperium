"""Actual authenticated normal/Offline quiet hours and read-only Company schedule."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot import company_controls as company
from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel
from test_voice_studio_company_word_game import crew_room
from test_voice_studio_first_turn import setup
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaQuietHours={in:[],out:[],states:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='studio-quiet-hours-result')qaQuietHours.in.push(v);if(v.type==='studio-state')qaQuietHours.states++;});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='studio-quiet-hours')qaQuietHours.out.push(v);}return super.send(data);}};})()"""
ROOT = Path(__file__).resolve().parents[1]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / v
        for v in (
            "studio_quiet_hours.py",
            "store.py",
            "local_voice.py",
            "studio_state.py",
            "voice_lab/quiet_hours_panel.js",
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

    def prefs(s):
        return s.account("owner")["preferences"]

    def values(s):
        return prefs(s).get("quiet_start"), prefs(s).get("quiet_end")

    def effects(s):
        with s.read_db() as db:
            return {
                t: [tuple(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY rowid")]
                for t in ("company_controls", "tasks", "messages", "memories", "usage", "schedules")
            }

    def audit(s):
        with s.read_db() as db:
            return db.execute(
                "SELECT count(*) FROM activity WHERE account_id='owner' AND event='preferences-updated' AND json_extract(detail,'$.source')='studio-quiet-hours'"
            ).fetchone()[0]

    with TemporaryDirectory(prefix="vance-quiet-hours-studio-") as folder:
        directory = Path(folder)
        (directory / "normal").mkdir()
        (directory / "offline").mkdir()
        store, model, pilot = setup(directory / "normal")
        offline_store, offline_model, offline = setup(directory / "offline", offline=True)
        # Positive fixture schedule only. No running external worker or outbound
        # adapter; do not enable any actual owner schedule.
        company.configure(store, "owner", "habitat", "Company check-ins daily at 18:00 America/Chicago")
        company.configure(
            offline_store, "owner", "habitat", "Company check-ins weekly on Monday at 18:00 America/Chicago"
        )
        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("external provider forbidden")
                ) as outbound,
                browser(chrome, output, profile_prefix="vance-quiet-hours-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

                def connect(lab):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof el==='function'"
                        ),
                        seconds=25,
                    )
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js(
                        "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-quiet-hours-panel').closest('details').open=true"
                    )
                    until(lambda: js("!el('send').disabled"))
                    refresh()

                def refresh():
                    before = js("qaQuietHours.states")
                    js("studioRefresh()")
                    until(lambda: js(f"qaQuietHours.states>{before}"))

                def turn(lab, text, expected=None):
                    until(lambda: js("!el('send').disabled"))
                    js(
                        f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                    click("#send")
                    if expected:
                        until(
                            lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})"),
                            seconds=20,
                        )
                    until(
                        lambda: (
                            lab.session is not None and not lab.session.busy and lab.session.reply is None
                        ),
                        seconds=20,
                    )
                    until(lambda: js("!el('send').disabled"))
                    refresh()

                def set_field(field, value):
                    js(
                        f"{{const e=el('studio-quiet-hours-{field}');e.value={json.dumps(value)};e.dispatchEvent(new Event('change',{{bubbles:true}}));}}"
                    )

                def choose(mode, start=None, end=None):
                    until(
                        lambda: js(
                            "!el('studio-quiet-hours-panel').hidden&&!el('studio-quiet-hours-mode').disabled"
                        )
                    )
                    set_field("mode", mode)
                    if start is not None:
                        set_field("start", start)
                        set_field("end", end)
                    assert js("el('studio-quiet-hours-apply').disabled")

                def preview():
                    click("#studio-quiet-hours-preview")
                    until(
                        lambda: js(
                            "qaQuietHours.in.at(-1)?.result?.status==='preview'&&!el('studio-quiet-hours-apply').disabled&&!el('studio-quiet-hours-candidate').hidden"
                        )
                    )

                def apply(status="saved"):
                    before = js("qaQuietHours.in.length")
                    click("#studio-quiet-hours-apply")
                    until(
                        lambda: js(
                            f"qaQuietHours.in.length>{before}&&qaQuietHours.in.at(-1).result.status==={json.dumps(status)}"
                        )
                    )

                def hidden():
                    return js(
                        "el('studio-quiet-hours-panel').hidden&&el('studio-quiet-hours-apply').disabled&&!el('studio-quiet-hours-saved').textContent&&!el('studio-quiet-hours-schedule').textContent"
                    )

                def leave():
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                    assert hidden()

                with room(pilot) as lab:
                    connect(lab)
                    before = effects(store)
                    communication = prefs(store).get("communication")
                    assert values(store) == (None, None)
                    choose("all-day")
                    preview()
                    assert values(store) == (None, None) and audit(store) == 0 and effects(store) == before
                    assert js(
                        "el('studio-quiet-hours-candidate').textContent.includes('Blocked by quiet hours')"
                    )
                    apply()
                    assert (
                        values(store) == ("00:00", "00:00")
                        and audit(store) == 1
                        and prefs(store).get("communication") == communication
                        and effects(store) == before
                    )
                    choose("window", "22:00", "07:00")
                    preview()
                    store.set_preferences("owner", {"quiet_start": "08:00", "quiet_end": "09:00"})
                    apply("changed")
                    assert values(store) == ("08:00", "09:00") and audit(store) == 1
                    until(
                        lambda: js(
                            "el('studio-quiet-hours-status').textContent.includes('changed elsewhere')&&el('studio-quiet-hours-apply').disabled"
                        )
                    )
                    choose("window", "17:00", "19:00")
                    preview()
                    apply()
                    assert (
                        values(store) == ("17:00", "19:00") and audit(store) == 2 and effects(store) == before
                    )
                    js("ws.send(JSON.stringify(qaQuietHours.out.at(-1)))")
                    until(lambda: js("qaQuietHours.in.at(-1).result.status==='changed'"))
                    assert audit(store) == 2
                    js("el('studio-quiet-hours-panel').scrollIntoView({block:'center'})")
                    screenshot("quiet-hours-desktop")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=320,
                        height=568,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("el('studio-quiet-hours-mode').scrollIntoView({block:'center'})")
                    assert js(
                        "document.documentElement.scrollWidth<=innerWidth&&el('studio-quiet-hours-preview').getBoundingClientRect().height>=44"
                    )
                    screenshot("quiet-hours-mobile")
                    rpc("Emulation.clearDeviceMetricsOverride")
                    mark("exact-preview-explicit-save-cas-conflict-duplicate-no-work-mobile")

                    turn(lab, "Company on habitat")
                    until(
                        lambda: js(
                            "!el('studio-quiet-hours-checkin').hidden&&el('studio-quiet-hours-editor').hidden"
                        )
                    )
                    assert js(
                        "el('studio-quiet-hours-schedule').textContent.includes('daily at 18:00 America/Chicago')&&el('studio-quiet-hours-slot-policy').textContent.includes('Blocked by quiet hours')"
                    )
                    js("el('studio-quiet-hours-panel').scrollIntoView({block:'center'})")
                    screenshot("saved-checkin-quiet-conflict")
                    frame = {
                        "type": "studio-quiet-hours",
                        "request": "a" * 24,
                        "scope": js("companyScope"),
                        "generation": js("generation"),
                        "operation": "save",
                        "mode": "off",
                        "start": None,
                        "end": None,
                        "expected": {"timezone": "America/Chicago", "start": "17:00", "end": "19:00"},
                    }
                    js(f"ws.send(JSON.stringify({json.dumps(frame)}))")
                    until(lambda: js("qaQuietHours.in.at(-1).request==='aaaaaaaaaaaaaaaaaaaaaaaa'"))
                    assert js("qaQuietHours.in.at(-1).result.status==='unavailable'") and values(store) == (
                        "17:00",
                        "19:00",
                    )
                    click("#checkin-off")
                    until(lambda: company.settings(store, "owner", "habitat")["cadence"] == "off")
                    until(lambda: js("!el('send').disabled"))
                    refresh()
                    until(
                        lambda: js(
                            "el('studio-quiet-hours-schedule').textContent.includes('Off · No schedule enabled')"
                        )
                    )
                    assert not [r for r in effects(store)["tasks"] if r[2] == "sms"]
                    click("#priority")
                    until(hidden)
                    turn(lab, "Resume company")
                    turn(lab, "Company off")
                    until(lambda: js("!el('studio-quiet-hours-editor').hidden"))
                    leave()
                    mark(
                        "connected-current-saved-checkin-quiet-conflict-private-edit-rejected-existing-pause-mute"
                    )

                with room(offline) as lab:
                    connect(lab)
                    base = effects(offline_store)
                    choose("window", "20:00", "07:00")
                    preview()
                    apply()
                    assert values(offline_store) == ("20:00", "07:00") and effects(offline_store) == base
                    assert js("el('studio-quiet-hours-checkin').hidden")
                    turn(lab, "Company on habitat")
                    assert (
                        hidden()
                        and company.settings(offline_store, "owner", "habitat")["cadence"] == "weekly"
                    )
                    turn(lab, "Company off")
                    until(lambda: js("!el('studio-quiet-hours-editor').hidden"))
                    choose("off")
                    preview()
                    apply()
                    assert values(offline_store) == (None, None)
                    js(
                        "Object.defineProperty(document,'hidden',{value:true,configurable:true});Object.defineProperty(document,'visibilityState',{value:'hidden',configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
                    )
                    assert hidden()
                    js(
                        "delete document.hidden;delete document.visibilityState;document.dispatchEvent(new Event('visibilitychange'))"
                    )
                    refresh()
                    until(lambda: js("!el('studio-quiet-hours-editor').hidden"))
                    with offline_store.db() as db:
                        db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
                    js("studioRefresh()")
                    until(hidden, seconds=20)
                    if js("el('studio-header-state').textContent!=='Session ended'"):
                        leave()
                    mark("offline-quiet-save-no-connected-schedule-access-hidden-recovery-revoke")

                with TemporaryDirectory(prefix="vance-quiet-hours-crew-") as crew_folder:
                    crew_store = Store(Path(crew_folder) / "pilot.sqlite3", clock=time.time)
                    crew_store.register_local("crew-quiet-hours", "America/Chicago")
                    crew_model = LocalModel()
                    crew = Pilot(crew_store, reasoner=crew_model, sms_adapter=None, daily_model_calls=0)
                    try:
                        with crew_room(crew, "crew-quiet-hours") as lab:
                            try:
                                connect(lab)
                                assert hidden()
                                turn(lab, "Company on personal")
                                assert hidden()
                                leave()
                            finally:
                                rpc("Page.navigate", url="about:blank")
                                assert lab.idle.wait(10)
                        assert not crew_model.calls
                    finally:
                        crew.close()
                    mark("separate-crew-excluded")
                assert outbound.call_count == 0
            assert (
                not model.calls
                and not offline_model.calls
                and hashes == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
            )
            markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
            assert (
                len(markers) == 1
                and markers[0]["verified_closed"]
                and markers[0]["body_state"] == "completed"
            )
            mark(
                "closed",
                complete=True,
                provider_calls=0,
                model_calls=0,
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

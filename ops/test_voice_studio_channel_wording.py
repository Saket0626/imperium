"""Actual authenticated Studio wording lane controls; no model/provider or text delivery."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.profiles import effective_profile, preview_profile, validate_communication
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel
from test_voice_studio_company_word_game import crew_room
from test_voice_studio_first_turn import setup
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaWording={out:[],in:[],turns:0};window.WebSocket=class extends Native{constructor(...args){super(...args);this.addEventListener('message',({data})=>{if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='studio-wording-channel-result')qaWording.in.push(v);}});}send(raw){if(typeof raw==='string'){const v=JSON.parse(raw);if(v.type==='studio-wording-channel-change')qaWording.out.push(v);if(v.type==='text')qaWording.turns++;}return super.send(raw);}};})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {"complete": False, "spend": 0, "stages": []}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    def communication(store):
        return validate_communication(store.account("owner")["preferences"]["communication"])

    def effects(store):
        with store.read_db() as db:
            return {
                table: [tuple(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in ("messages", "tasks", "usage", "memories", "schedules")
            }

    def audit(store):
        with store.read_db() as db:
            return db.execute(
                "SELECT count(*) FROM activity WHERE account_id='owner' AND event='preferences-updated' AND json_extract(detail,'$.source')='studio-channel-wording'"
            ).fetchone()[0]

    def seed(store):
        store.set_preferences(
            "owner",
            {
                "communication": {
                    "wording_profile": "friend",
                    "channel_profiles": {"voice": "butler"},
                    "voice": {
                        "stock_voice_id": "pocket-alba",
                        "speed": 0.8,
                        "accent": "en-GB",
                        "language": "en",
                        "expressiveness": 0.4,
                    },
                }
            },
        )

    with TemporaryDirectory(prefix="vance-channel-wording-fixture-") as folder:
        directory = Path(folder)
        (directory / "normal").mkdir()
        (directory / "offline").mkdir()
        store, model, pilot = setup(directory / "normal")
        offline_store, offline_model, offline = setup(directory / "offline", offline=True)
        seed(store)
        seed(offline_store)
        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("external provider request forbidden")
                ) as external,
                browser(chrome, output, profile_prefix="vance-channel-wording-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

                def hidden():
                    return js(
                        "el('studio-channel-wording').hidden&&el('studio-channel-wording-default').textContent===''&&el('studio-channel-wording-sms-saved').textContent===''&&el('studio-channel-wording-voice-saved').textContent===''&&el('studio-channel-wording-sms-save').disabled"
                    )

                def enter(lab, eligible=True):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof el==='function'"
                        ),
                        seconds=25,
                    )
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
                    if eligible:
                        until(
                            lambda: js(
                                "!el('studio-channel-wording').hidden&&!el('studio-channel-wording-sms-preview').disabled"
                            )
                        )
                    else:
                        assert hidden()

                def choose(channel, profile):
                    js(
                        f"el('studio-channel-wording-{channel}-choice').value={json.dumps(profile)};el('studio-channel-wording-{channel}-choice').dispatchEvent(new Event('change',{{bubbles:true}}))"
                    )

                def preview(channel, profile):
                    click(f"#studio-channel-wording-{channel}-preview")
                    assert js(
                        f"el('studio-channel-wording-{channel}-sample').textContent"
                    ) == preview_profile(profile)

                def commit(channel, profile, *, reset=False, outcome="saved"):
                    before = js("qaWording.out.length")
                    click(f"#studio-channel-wording-{channel}-{'reset' if reset else 'save'}")
                    until(
                        lambda: js(
                            f"qaWording.out.length==={before + 1}&&qaWording.in.some(v=>v.request===qaWording.out.at(-1).request)"
                        ),
                        seconds=10,
                    )
                    frame = js("qaWording.out.at(-1)")
                    result = js("qaWording.in.find(v=>v.request===qaWording.out.at(-1).request).result")
                    assert set(frame) == {
                        "type",
                        "request",
                        "scope",
                        "generation",
                        "channel",
                        "profile",
                        "expected",
                    }
                    assert (
                        frame["channel"] == channel
                        and frame["profile"] == profile
                        and result["status"] == outcome
                    ), (frame, result)
                    return frame, result

                def send(lab, command):
                    until(lambda: js("!el('send').disabled"), seconds=20)
                    js(
                        f"el('text').value={json.dumps(command)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                    click("#send")
                    until(lambda: js("studioCompanyActive===true&&!el('send').disabled"), seconds=20)
                    until(
                        lambda: (
                            lab.session is not None and lab.session.reply is None and not lab.session.busy
                        ),
                        seconds=20,
                    )

                def leave():
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                    assert hidden()

                with room(pilot) as lab:
                    enter(lab)
                    baseline = communication(store)
                    initial_effects, initial_audit = effects(store), audit(store)
                    assert js(
                        "el('studio-wording').value==='friend'&&el('studio-profile').textContent==='Butler'&&el('studio-channel-wording-default').textContent==='Saved default · Friend'&&el('studio-channel-wording-sms-saved').textContent==='Friend · follows default'&&el('studio-channel-wording-voice-saved').textContent==='Butler · saved override'"
                    )
                    choose("sms", "robotic")
                    preview("sms", "robotic")
                    choose("voice", "friend")
                    preview("voice", "friend")
                    assert (
                        js("qaWording.out.length===0&&qaWording.turns===0")
                        and communication(store) == baseline
                        and effects(store) == initial_effects
                    )
                    js("el('studio-channel-wording').scrollIntoView({block:'center'})")
                    screenshot("channel-wording-previews")
                    frame, _ = commit("sms", "robotic")
                    assert (
                        effective_profile(store.account("owner")["preferences"], "sms") == "robotic"
                        and effective_profile(store.account("owner")["preferences"], "voice") == "butler"
                    )
                    assert js(
                        "el('studio-channel-wording-sms-saved').textContent==='Robotic · saved override'&&el('studio-channel-wording-voice-saved').textContent==='Butler · saved override'"
                    )
                    # The same exact request cannot duplicate the write or audit.
                    sent_count = js("qaWording.in.length")
                    js(f"ws.send(JSON.stringify({json.dumps(frame)}))")
                    until(lambda: js(f"qaWording.in.length>{sent_count}"))
                    assert (
                        js("qaWording.in.at(-1).result.status==='changed'")
                        and audit(store) == initial_audit + 1
                    )
                    choose("voice", "robotic")
                    _, _ = commit("voice", "robotic")
                    until(
                        lambda: js(
                            "el('studio-profile').textContent==='Robotic'&&el('studio-wording').value==='friend'"
                        )
                    )
                    assert (
                        communication(store)["voice"] == baseline["voice"]
                        and communication(store)["analysis"] == baseline["analysis"]
                    )
                    commit("voice", None, reset=True)
                    assert communication(store)["channel_profiles"] == {"sms": "robotic"}
                    assert effects(store) == initial_effects and audit(store) == initial_audit + 3
                    mark(
                        "exact-preview-independent-channel-save-reset-default-and-duplicate",
                        synthetic_audit_writes=3,
                    )

                    # A concurrent authorized settings update is not overwritten by the stale expected snapshot.
                    choose("sms", "butler")
                    store.set_preferences(
                        "owner",
                        {"communication": {"channel_profiles": {"sms": "robotic", "voice": "friend"}}},
                    )
                    commit("sms", "butler", outcome="changed")
                    assert js(
                        "el('studio-channel-wording-status').textContent.includes('changed elsewhere')&&el('studio-channel-wording-voice-saved').textContent==='Friend · saved override'"
                    )
                    assert (
                        communication(store)["channel_profiles"] == {"sms": "robotic", "voice": "friend"}
                        and audit(store) == initial_audit + 3
                    )
                    choose("sms", "butler")
                    commit("sms", "butler")
                    assert communication(store)["channel_profiles"] == {"sms": "butler", "voice": "friend"}
                    mark("concurrent-wording-change-rechecks-exact-expectation", synthetic_audit_writes=4)

                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=320,
                        height=568,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("el('studio-channel-wording-sms').scrollIntoView({block:'center'})")
                    geometry = js(
                        "(()=>{const r=el('studio-channel-wording').getBoundingClientRect(),b=[...el('studio-channel-wording').querySelectorAll('button')].map(e=>e.getBoundingClientRect());return {width:r.width,minButton:Math.min(...b.map(x=>x.height)),inside:b.every(x=>x.left>=r.left&&x.right<=r.right),overflow:document.documentElement.scrollWidth>innerWidth};})()"
                    )
                    assert geometry["minButton"] >= 44 and geometry["inside"] and not geometry["overflow"], (
                        geometry
                    )
                    screenshot("channel-wording-mobile-sms")
                    js("el('studio-channel-wording-voice').scrollIntoView({block:'center'})")
                    screenshot("channel-wording-mobile-voice")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=1440,
                        height=1100,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("el('studio-channel-wording').scrollIntoView({block:'center'})")
                    screenshot("channel-wording-desktop")
                    mark("mobile-320-touch-size-and-layout", mobile=geometry)

                    # Actual legacy global Apply/reset still use the trusted text preference lane.
                    js("el('studio-wording').value='robotic'")
                    click("#studio-style-apply")
                    until(
                        lambda: (
                            communication(store)["wording_profile"] == "robotic"
                            and "voice" not in communication(store)["channel_profiles"]
                        ),
                        seconds=20,
                    )
                    until(
                        lambda: js(
                            "!el('studio-channel-wording').hidden&&el('studio-channel-wording-default').textContent==='Saved default · Robotic'&&el('studio-channel-wording-voice-saved').textContent==='Robotic · follows default'"
                        ),
                        seconds=20,
                    )
                    assert communication(store)["channel_profiles"] == {"sms": "butler"}
                    click("#studio-style-reset")
                    until(
                        lambda: (
                            communication(store)["wording_profile"] == "friend"
                            and not communication(store)["channel_profiles"]
                        ),
                        seconds=20,
                    )
                    until(
                        lambda: js(
                            "!el('studio-channel-wording').hidden&&el('studio-channel-wording-default').textContent==='Saved default · Friend'"
                        ),
                        seconds=20,
                    )
                    assert communication(store)["voice"] == baseline["voice"]
                    send(lab, "Company on personal")
                    until(hidden)
                    before = communication(store)
                    # Even a direct, otherwise well-shaped test frame in private mode is rejected by the host.
                    prior = js("qaWording.in.length")
                    js(
                        "ws.send(JSON.stringify({type:'studio-wording-channel-change',request:'f'.repeat(24),scope:companyScope,generation,channel:'sms',profile:'butler',expected:{default:'friend',sms:null,voice:null}}))"
                    )
                    until(lambda: js(f"qaWording.in.length>{prior}"))
                    assert (
                        js("qaWording.in.at(-1).result.status==='unavailable'")
                        and communication(store) == before
                    )
                    click("#priority")
                    until(hidden)
                    leave()
                    mark("legacy-global-style-and-private-mute-fence")

                with room(offline) as lab:
                    enter(lab)
                    assert js("studioOwnerOffline===true")
                    before, saved_voice = effects(offline_store), communication(offline_store)["voice"]
                    choose("sms", "butler")
                    preview("sms", "butler")
                    commit("sms", "butler")
                    assert communication(offline_store)["channel_profiles"] == {
                        "sms": "butler",
                        "voice": "butler",
                    }
                    assert (
                        communication(offline_store)["voice"] == saved_voice
                        and effects(offline_store) == before
                    )
                    js(
                        "Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
                    )
                    until(hidden)
                    js("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
                    until(
                        lambda: js(
                            "!el('studio-channel-wording').hidden&&el('studio-channel-wording-sms-saved').textContent==='Butler · saved override'"
                        )
                    )
                    assert js("el('studio-channel-wording-sms-sample').hidden")
                    before_revoke = communication(offline_store)
                    with offline_store.db() as db:
                        db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
                    js("studioRefresh()")
                    until(hidden, seconds=20)
                    js("el('studio-channel-wording-sms-reset').click()")
                    assert communication(offline_store) == before_revoke
                    if js("el('studio-header-state').textContent!=='Session ended'"):
                        leave()
                    mark("offline-saved-wording-no-carrier-enable-hidden-recovery-revoke")

                # Independent local crew cannot see or activate owner channel preferences.
                with TemporaryDirectory(prefix="vance-channel-wording-crew-") as crew_directory:
                    crew_store = Store(Path(crew_directory) / "pilot.sqlite3", clock=time.time)
                    crew_store.register_local("crew-wording-fixture", "America/Chicago")
                    crew_model = LocalModel()
                    crew = Pilot(crew_store, reasoner=crew_model, sms_adapter=None, daily_model_calls=0)
                    try:
                        with crew_room(crew, "crew-wording-fixture") as lab:
                            try:
                                enter(lab, eligible=False)
                                leave()
                            finally:
                                rpc("Page.navigate", url="about:blank")
                                assert lab.idle.wait(10)
                        assert not crew_model.calls
                    finally:
                        crew.close()
                    mark("separate-crew-negative")
                assert external.call_count == 0
            assert not model.calls and not offline_model.calls
            marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
            assert (
                len(marker) == 1
                and marker[0]["verified_closed"] is True
                and marker[0]["body_state"] == "completed"
            )
            mark("closed", complete=True, provider_calls=0, model_calls=0, browser_closed=True)
            return report
        finally:
            pilot.close()
            offline.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--chrome", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

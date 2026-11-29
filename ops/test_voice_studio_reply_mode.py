"""Actual disposable Studio reply-mode control, no native/real provider/audio."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from test_voice_studio_presentation import INSTRUMENT, PROPOSAL, TEXT, SPEECH, room, journal
import test_pilot_revisions as existing_revision_fixture
from test_voice_studio_spoken_wait import FixturePocket
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]


def sources():
    paths = (
        "ops/test_voice_studio_reply_mode.py",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/studio.css",
        "prototype/imperium/pilot/voice_lab/voice.js",
    )
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in paths}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "completed": False,
        "gates": {},
        "physical_listener": False,
        "physical_microphone": False,
        "native_model": False,
        "native_renderer": False,
        "source_sha256": sources(),
        "relay_closed": False,
    }
    fixture = existing_revision_fixture.RevisionTests()
    fixture.setUp()
    fixture.session.close()
    renderer = FixturePocket()
    try:
        with (
            patch("requests.Session.send", side_effect=AssertionError("external provider")) as outbound,
            room(fixture.pilot, renderer, report) as lab,
        ):
            with browser(chrome, output, profile_prefix="vance-reply-mode-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ):
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=1100,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                rpc("Page.addScriptToEvaluateOnNewDocument", source=INSTRUMENT)
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"), seconds=25
                )
                click("#setup-skip")
                until(
                    lambda: js(
                        "studioLocalReview&&!!neuralKey&&el('speak').checked&&!el('studio-reply-mode-toggle').disabled"
                    ),
                    seconds=12,
                )
                rpc(
                    "Runtime.evaluate",
                    expression="window.VancePcmSpeech.prepare()",
                    userGesture=True,
                    returnByValue=True,
                )
                until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)

                def mode():
                    return js(
                        "({checked:el('speak').checked,requested:speechRequested,pressed:el('studio-reply-mode-toggle').getAttribute('aria-pressed'),disabled:el('studio-reply-mode-toggle').disabled,label:el('studio-reply-mode-state').textContent})"
                    )

                def turns():
                    return journal(fixture.store, lab.session.id)["turns"]

                def send(text, state):
                    until(lambda: js("!el('send').disabled&&!pending&&!replyIsPlaying()"), seconds=15)
                    before = js("qa.presentationFrames.length")
                    js(f"el('text').value={json.dumps(text)};true")
                    click("#send")
                    until(lambda: js("qa.presentationFrames.length") > before, seconds=20)
                    frame = js("qa.presentationFrames.at(-1)")
                    generation = frame["generation"]
                    until(
                        lambda: any(
                            row["generation"] == generation and row["state"] == state for row in turns()
                        ),
                        seconds=20,
                    )
                    until(lambda: js("!pending&&!replyIsPlaying()"), seconds=12)
                    return frame

                def capture(name):
                    js(
                        "el('studio-reply-mode-toggle').scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});true"
                    )
                    screenshot(name)

                assert mode() == {
                    "checked": True,
                    "requested": True,
                    "pressed": "true",
                    "disabled": False,
                    "label": "Voice replies selected.",
                }
                report["gates"]["initial_checked_preference_visible"] = True
                first = send(PROPOSAL, "played")
                action = first["action_id"]
                assert action and fixture.store.task(action)["state"] == "proposed"
                saved = fixture.store.task(action)
                before_calls = len(fixture.model.contexts)
                before_records = len(renderer.records)
                before_turns = len(turns())
                existing_reads = list(fixture.calendar.reads)

                js("el('text').value='Unsent owner message';true")
                click("#studio-reply-mode-toggle")
                assert mode() == {
                    "checked": False,
                    "requested": False,
                    "pressed": "false",
                    "disabled": False,
                    "label": "Text only.",
                }
                assert js("el('text').value==='Unsent owner message'&&stream===null&&!micStarting")
                assert (
                    len(turns()) == before_turns
                    and len(renderer.records) == before_records
                    and len(fixture.model.contexts) == before_calls
                )
                capture("01-desktop-text-mode")
                # Actual keyboard activation of the same button; no separate preference.
                rpc("Page.bringToFront")
                js("el('studio-reply-mode-toggle').focus()")
                rpc(
                    "Input.dispatchKeyEvent",
                    type="rawKeyDown",
                    key=" ",
                    code="Space",
                    windowsVirtualKeyCode=32,
                    nativeVirtualKeyCode=32,
                )
                rpc(
                    "Input.dispatchKeyEvent",
                    type="keyUp",
                    key=" ",
                    code="Space",
                    windowsVirtualKeyCode=32,
                    nativeVirtualKeyCode=32,
                )
                until(lambda: mode()["pressed"] == "true")
                assert js(
                    "document.activeElement.id==='studio-reply-mode-toggle'&&el('text').value==='Unsent owner message'"
                )
                assert len(turns()) == before_turns and fixture.store.task(action) == saved
                report["gates"]["main_button_keyboard_same_checkbox_no_chat_or_work_mutation"] = True

                js("el('text').value='';true")
                click("#speak")
                assert mode()["pressed"] == "false" and mode()["label"] == "Text only."
                click("#speak")
                assert mode()["pressed"] == "true" and mode()["label"] == "Voice replies selected."
                text = send(TEXT, "displayed")
                assert text["presentation"]["mode"] == "text" and mode()["pressed"] == "false"
                assert len(renderer.records) == before_records and len(fixture.model.contexts) == before_calls
                voice = send(SPEECH, "played")
                assert voice["presentation"]["mode"] == "speech" and mode()["pressed"] == "true"
                assert len(renderer.records) > before_records and len(fixture.model.contexts) == before_calls
                assert (
                    fixture.store.task(action) == saved
                    and fixture.calendar.reads == existing_reads
                    and fixture.calendar.writes == []
                )
                report["gates"][
                    "voice_settings_and_natural_mode_commands_sync_no_model_or_external_write"
                ] = True

                # Controlled renderer availability change using the actual preference event.
                js(
                    "window.fixtureVoiceList=voices;voices=[];el('neural').checked=false;el('neural').dispatchEvent(new Event('change',{bubbles:true}));true"
                )
                assert (
                    mode()["disabled"]
                    and mode()["pressed"] == "false"
                    and "local voice unavailable" in mode()["label"]
                )
                assert js("!toggleChatReplyMode()&&stream===null")
                capture("02-renderer-unavailable")
                js(
                    "voices=window.fixtureVoiceList;delete window.fixtureVoiceList;el('neural').checked=true;el('neural').dispatchEvent(new Event('change',{bubbles:true}));true"
                )
                assert not mode()["disabled"] and mode()["pressed"] == "true"
                report["gates"]["renderer_absence_truthful_and_recovery"] = True

                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=360,
                    height=800,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                capture("03-mobile-voice-mode")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&(()=>{const r=el('studio-reply-mode-toggle').getBoundingClientRect();return r.height>=44&&r.width>0&&r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight})()"
                )
                assert js("el('studio-reply-mode-toggle').getAttribute('aria-controls')==='speak'")
                report["gates"]["mobile_full_control_and_accessibility"] = True

                click("#priority")
                until(
                    lambda: mode()["disabled"] and "Paused for human communication" in mode()["label"],
                    seconds=8,
                )
                assert (
                    not mode()["requested"]
                    and mode()["pressed"] == "false"
                    and js("!toggleChatReplyMode()&&stream===null")
                )
                capture("04-priority-muted")
                click("#leave")
                until(lambda: mode()["label"] == "Session ended.", seconds=5)
                assert mode()["disabled"] and mode()["pressed"] == "false"
                report["gates"]["priority_mute_and_end_disable_control"] = True
                report["gates"]["no_physical_microphone_or_provider"] = (
                    fixture.calendar.writes == [] and not outbound.called
                )
                report["completed"] = all(report["gates"].values())
        assert not outbound.called
    finally:
        fixture.pilot.close()
        fixture.doCleanups()
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        report["sources_unchanged"] = sources() == report["source_sha256"]
        report["completed"] = report["completed"] and all(
            report.get(key) for key in ("relay_closed", "chrome_closed", "sources_unchanged")
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["completed"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

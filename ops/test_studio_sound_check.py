"""Actual muted Chromium WebAudio tone and explicit user-report onboarding UX.

Controller fixture is local, not a physical hearing or Windows mixer test.
"""

import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

from test_studio_onboarding_flow import MEASURE
from test_voice_studio_ui import Handler, until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual muted Chromium WebAudio; local controller fixture, simulated owner self-report, not physical hearing",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with browser(chrome, output, profile_prefix="vance-sound-check-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ):
                rpc("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/")
                until(lambda: js("Boolean(window.summary)&&document.body.dataset.stage==='welcome'"))
                click("#setup-next")
                until(lambda: js("document.body.dataset.stage==='audio'"))
                root = "document.getElementById('speaker-check')"
                feedback = "document.getElementById('speaker-check-feedback')"
                recovery = "document.getElementById('speaker-recovery')"
                status = "document.getElementById('speaker-check-status')"

                def idle():
                    return js(
                        f"{feedback}.hidden&&{recovery}.hidden&&{status}.textContent===''&&{root}.textContent==='Play test sound'"
                    )

                def play():
                    rpc(
                        "Runtime.evaluate", expression=f"{root}.click()", userGesture=True, returnByValue=True
                    )
                    until(
                        lambda: js(
                            f"{status}.textContent==='Browser playback finished. Did you hear the test sound?'"
                        )
                    )
                    assert js(
                        f"!{feedback}.hidden&&{recovery}.hidden&&!document.getElementById('speaker-heard').disabled&&!document.getElementById('speaker-no-sound').disabled"
                    )

                assert idle()
                assert js("document.querySelector('.artwork-image.active').src.endsWith('/sound-study.jpg')")
                play()
                assert js(
                    f"!{status}.textContent.includes('You reported')&&document.getElementById('speaker-heard').textContent==='I heard it'"
                )
                screenshot("sound-browser-complete-awaiting-owner")
                click("#speaker-no-sound")
                assert js(
                    f"!{recovery}.hidden&&{feedback}.hidden&&{status}.textContent.startsWith('You reported no audible sound')"
                )
                assert js(
                    f"{recovery}.textContent.includes('Volume mixer')&&{recovery}.textContent.includes('Chrome’s mute and volume')&&{recovery}.textContent.includes('selected speakers or headphones')&&{recovery}.textContent.includes('browser tab or site')&&{recovery}.textContent.includes('continue setup without sound')"
                )
                assert js(
                    f"{root}.textContent==='Replay test sound'&&!document.getElementById('setup-next').disabled"
                )
                screenshot("sound-no-audio-recovery-desktop")
                mark("muted-browser-completion-not-hearing-and-recovery", physical_hearing_verified=False)
                play()
                click("#speaker-heard")
                assert js(
                    f"{status}.textContent==='You reported hearing the test sound.'&&{feedback}.hidden&&{recovery}.hidden"
                )
                # Exercise the real hook that production voice.js calls before
                # an expressive stock preview; no voice process is run here.
                js(
                    "document.getElementById('setup-stock-voice').hidden=false;document.getElementById('setup-stock-voice-status').textContent='Voice sample ready (fixture).';window.vanceStopSetupChecks()"
                )
                assert js(
                    f"{status}.textContent==='You reported hearing the test sound.'&&document.getElementById('setup-stock-voice-status').textContent==='Voice sample ready (fixture).'"
                )
                screenshot("sound-user-confirmed-separate-voice-sample")
                mark("explicit-user-report-replay-and-separate-voice-hook", actual_stock_voice_audio=False)

                # Starting a replay invalidates the prior report. Leave the
                # page before the 400ms oscillator can settle.
                rpc(
                    "Runtime.evaluate",
                    expression=f"{root}.click();document.getElementById('setup-next').click()",
                    userGesture=True,
                    returnByValue=True,
                )
                until(lambda: js("document.body.dataset.stage==='rhythm'"))
                time.sleep(0.7)
                assert idle()
                click("#setup-back")
                assert idle()
                rpc(
                    "Runtime.evaluate",
                    expression=f"{root}.click();window.vanceStopSetupChecks()",
                    userGesture=True,
                    returnByValue=True,
                )
                time.sleep(0.7)
                assert idle()
                play()
                js(
                    "Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
                )
                assert idle()
                js(
                    "Object.defineProperty(document,'hidden',{value:false,configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
                )
                assert idle()
                # Retired hidden controls cannot author a report.
                js("document.getElementById('speaker-heard').dispatchEvent(new Event('click'))")
                assert idle()
                js(
                    "window.fixtureAudioContext=window.AudioContext;window.AudioContext=class{constructor(){throw Error('synthetic audio unavailable')}}"
                )
                click("#speaker-check")
                until(lambda: js(f"{status}.textContent.startsWith('The browser could not complete')"))
                assert js(f"{feedback}.hidden&&!{recovery}.hidden&&{root}.textContent==='Replay test sound'")
                js("window.AudioContext=window.fixtureAudioContext;delete window.fixtureAudioContext")
                mark("stop-step-hidden-retirement-and-no-stale-report")

                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=568,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                click("#setup-back")
                click("#setup-next")
                until(
                    lambda: js(
                        "getComputedStyle(document.querySelector('.artwork-image.active')).opacity==='1'"
                    )
                )
                state = js(MEASURE)
                assert (
                    state["stage"] == "audio"
                    and state["scrollY"] <= 1
                    and state["artVisible"] == state["artHeight"]
                    and not state["horizontalOverflow"]
                )
                assert (
                    0 <= state["next"]["top"] < state["next"]["bottom"] <= 569
                    and state["micCheck"]["bottom"] <= state["footer"]["top"] + 1
                )
                screenshot("sound-320x568-first-arrival")
                play()
                click("#speaker-no-sound")
                js(f"{recovery}.scrollIntoView({{block:'center',behavior:'instant'}})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                assert js(
                    f"{recovery}.getBoundingClientRect().left>=0&&{recovery}.getBoundingClientRect().right<=innerWidth"
                )
                screenshot("sound-320x568-recovery")
                click("#setup-next")
                until(lambda: js("document.body.dataset.stage==='rhythm'"))
                assert idle()
                click("#setup-back")
                assert idle()
                play()
                click("#speaker-no-sound")
                click("#setup-skip")
                until(lambda: js("document.body.dataset.stage==='room'"))
                assert idle()
                click("#setup-again")
                click("#setup-next")
                assert idle()
                click("#setup-exit")
                assert (
                    js("document.getElementById('studio-header-state').textContent==='Session ended'")
                    and idle()
                )
                mark(
                    "short-phone-art-continue-recovery-and-optional-skip",
                    short_phone=state,
                    no_horizontal_overflow=True,
                )
        finally:
            server.shutdown()
            worker.join(3)
            assert not worker.is_alive()
    markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
    assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
    if markers[0]["mechanism"] == "windows-child-job":
        assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
    mark("closed", complete=True, windows_mixer_changed=False, strict_browser_closed=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

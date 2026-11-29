"""Actual responsive Chromium onboarding presentation; controller fixture only."""

import argparse
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import threading

from test_voice_studio_ui import Handler, UI, until
from test_voice_studio_workflow import browser


SIZES = ((1440, 900), (1240, 760), (430, 932), (390, 844), (360, 640), (320, 568))
STEPS = (("welcome", "assistant-workspace.jpg"), ("audio", "sound-study.jpg"), ("rhythm", "rhythm-study.jpg"))
MEASURE = """(() => {
  const rect=id=>{const b=document.getElementById(id).getBoundingClientRect();return {top:b.top,bottom:b.bottom,left:b.left,right:b.right,height:b.height};};
  const art=document.querySelector('.artwork-frame').getBoundingClientRect();
  const active=document.querySelector('.artwork-image.active');
  const foot=document.querySelector('#studio-onboarding .step-nav');
  const heading=document.querySelector('.step:not([hidden]) h1').getBoundingClientRect();
  const firstRhythm=document.querySelector('.choices label').getBoundingClientRect();
  const f=foot.getBoundingClientRect(),h=innerHeight;
  return {stage:document.body.dataset.stage,viewport:[innerWidth,h],documentHeight:document.documentElement.scrollHeight,scrollY,
    horizontalOverflow:document.documentElement.scrollWidth>innerWidth,
    artVisible:Math.max(0,Math.min(h,art.bottom)-Math.max(0,art.top)),artHeight:art.height,
    activeImage:new URL(active.src).pathname,activeImageLoaded:active.complete&&active.naturalWidth>0,
    activeArtOpacity:getComputedStyle(active).opacity,artTransition:getComputedStyle(active).transitionDuration,
    contentAnimation:getComputedStyle(document.querySelector('.step:not([hidden])')).animationName,
    footer:{top:f.top,bottom:f.bottom,position:getComputedStyle(foot).position,paddingBottom:getComputedStyle(foot).paddingBottom},
    next:rect('setup-next'),exit:rect('setup-exit'),micCheck:rect('mic-check'),firstRhythm:{top:firstRhythm.top,bottom:firstRhythm.bottom},heading:{top:heading.top,bottom:heading.bottom},
    focus:document.activeElement?.tagName,focusText:document.activeElement?.textContent?.trim()};
})()"""


def run(chrome, output, improved):
    output.mkdir(parents=True, exist_ok=False)
    results = []
    hashes = {name: sha256((UI / "assets" / name).read_bytes()).hexdigest() for _, name in STEPS}
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            with browser(chrome, output) as (rpc, js, click, screenshot):

                def navigate(width, height):
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=width,
                        height=height,
                        deviceScaleFactor=1,
                        mobile=width <= 700,
                    )
                    rpc("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/")
                    until(lambda: js("Boolean(window.summary)&&document.body.dataset.stage==='welcome'"))
                    assert js("typeof window.VanceCompanyWordGamePanel==='object'&&typeof window.VanceLeadFollowupPanel==='object'&&typeof window.VanceReminderEntryPanel==='object'&&typeof window.VanceConversationActivity==='object'&&typeof window.VanceNwsPublicForecastPanel==='object'&&typeof window.VanceTasksCreateEntryPanel==='object'&&document.getElementById('studio-nws-public-forecast').hidden&&document.getElementById('studio-tasks-create-control').hidden")
                    js("document.fonts.ready.then(()=>true)")
                    # Exercise the presentational footprint of an admitted local
                    # expressive preview, without calling a speech process.
                    js(
                        "document.getElementById('setup-stock-voice').hidden=false;document.getElementById('setup-stock-voice-status').textContent='Hear Alba, your current expressive voice.'"
                    )
                    until(
                        lambda: js(
                            "[...document.querySelectorAll('.artwork-image')].every(x=>x.complete&&x.naturalWidth>0)"
                        )
                    )

                def settled():
                    until(
                        lambda: js(
                            "getComputedStyle(document.querySelector('.artwork-image.active')).opacity==='1'&&[...document.querySelectorAll('.artwork-image:not(.active)')].every(x=>getComputedStyle(x).opacity==='0')"
                        )
                    )

                def measure(width, height, stage, phase):
                    settled()
                    state = js(MEASURE)
                    state.update(width=width, height=height, phase=phase)
                    assert state["stage"] == stage and state["activeImageLoaded"]
                    assert state["activeImage"].endswith(dict(STEPS)[stage])
                    assert not state["horizontalOverflow"], state
                    if improved and width <= 700 and phase in {"stage-arrival", "back-arrival"}:
                        assert state["scrollY"] <= 1 and state["artVisible"] == state["artHeight"], state
                        assert (
                            0 <= state["next"]["top"] < state["next"]["bottom"] <= state["viewport"][1] + 1
                        ), state
                        assert state["footer"]["position"] == "sticky", state
                        if stage == "audio":
                            assert (
                                0
                                <= state["micCheck"]["top"]
                                < state["micCheck"]["bottom"]
                                <= state["footer"]["top"] + 1
                            ), state
                        elif stage == "rhythm":
                            assert (
                                0
                                <= state["firstRhythm"]["top"]
                                < state["firstRhythm"]["bottom"]
                                <= state["footer"]["top"] + 1
                            ), state
                    results.append(state)
                    screenshot(f"{width}x{height}-{stage}-{phase}")
                    return state

                for width, height in SIZES:
                    navigate(width, height)
                    measure(width, height, "welcome", "stage-arrival")
                    for stage, _ in STEPS[1:]:
                        if improved:
                            js("window.scrollTo(0,document.documentElement.scrollHeight)")
                        js("document.getElementById('setup-next').scrollIntoView({block:'end'})")
                        click("#setup-next")
                        state = measure(width, height, stage, "stage-arrival")
                        assert state["focus"] == "H1", state
                    # Back from the lower page is also a fresh illustration.
                    js("document.getElementById('setup-back').scrollIntoView({block:'end'})")
                    click("#setup-back")
                    measure(width, height, "audio", "back-arrival")

                # Keyboard-only transition and focus visibility on shortest
                # phone. No fake mic or sound playback is initiated.
                (output / "stage-measurements.json").write_text(
                    json.dumps(results, indent=2), encoding="utf-8"
                )
                navigate(320, 568)
                rpc("Page.bringToFront")
                assert js(
                    "document.getElementById('setup-next').focus();document.activeElement.id==='setup-next'"
                )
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
                until(lambda: js("document.body.dataset.stage==='audio'"))
                keyboard = []
                for _ in range(6):
                    rpc(
                        "Input.dispatchKeyEvent",
                        type="rawKeyDown",
                        key="Tab",
                        code="Tab",
                        windowsVirtualKeyCode=9,
                    )
                    rpc(
                        "Input.dispatchKeyEvent", type="keyUp", key="Tab", code="Tab", windowsVirtualKeyCode=9
                    )
                    focused = js(
                        "(()=>{const a=document.activeElement,r=a.getBoundingClientRect(),f=document.querySelector('#studio-onboarding .step-nav').getBoundingClientRect();return {id:a.id,top:r.top,bottom:r.bottom,footerTop:f.top,insideFooter:a.closest('.step-nav')!==null,viewport:innerHeight};})()"
                    )
                    keyboard.append(focused)
                    if improved and not focused["insideFooter"]:
                        limit = focused["viewport"] if focused["id"] == "setup-exit" else focused["footerTop"]
                        assert focused["top"] >= 0 and focused["bottom"] <= limit + 1, focused
                assert {"mic-check", "speaker-check", "setup-stock-preview"} <= set(
                    k["id"] for k in keyboard
                ), keyboard

                # Reduced motion keeps one exact active photo, without the
                # animation/crossfade. Simulate a nonzero safe-area inset via
                # the CSS variable; desktop emulation has a zero real inset.
                rpc(
                    "Emulation.setEmulatedMedia",
                    features=[{"name": "prefers-reduced-motion", "value": "reduce"}],
                )
                navigate(320, 568)
                click("#setup-next")
                reduced = measure(320, 568, "audio", "reduced-motion")
                assert reduced["artTransition"] == "0s" and reduced["contentAnimation"] == "none", reduced
                if improved:
                    js(
                        "document.getElementById('studio-onboarding').style.setProperty('--setup-safe-bottom','24px')"
                    )
                    safe = js(MEASURE)
                    assert float(safe["footer"]["paddingBottom"].removesuffix("px")) >= 24, safe
                    assert safe["next"]["bottom"] <= safe["viewport"][1] - 24 + 1, safe
                else:
                    safe = None
                # Opening or skipping from the bottom of setup should not
                # leave the workspace scrolled away from its first controls.
                js("window.scrollTo(0,document.documentElement.scrollHeight)")
                click("#setup-skip")
                until(lambda: js("document.body.dataset.stage==='room'"))
                opened = js("({scrollY,focus:document.activeElement.id})")
                if improved:
                    assert opened == {"scrollY": 0, "focus": "text"}, opened
                click("#setup-again")
                reopened = measure(320, 568, "welcome", "back-arrival")
                if improved:
                    assert reopened["focus"] == "H1", reopened
        finally:
            server.shutdown()
            server_thread.join(3)
    report = {
        "evidence": "real Chromium presentation with fixture controller; no mic, speech, model or external provider",
        "improved_gate": improved,
        "original_art_sha256": hashes,
        "rows": results,
        "keyboard": keyboard,
        "safe_area_simulated": safe,
        "opened_workspace": opened,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "rows": len(results),
                "mobile_arrivals": [
                    {
                        "width": r["width"],
                        "height": r["height"],
                        "stage": r["stage"],
                        "scrollY": r["scrollY"],
                        "next_visible": r["next"]["bottom"] <= r["viewport"][1],
                        "art_visible": r["artVisible"],
                    }
                    for r in results
                    if r["width"] <= 700 and r["phase"] == "stage-arrival"
                ],
                "keyboard": keyboard,
                "safe_area_simulated": safe is not None,
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expect-improved", action="store_true")
    options = parser.parse_args()
    run(options.chrome, options.output, options.expect_improved)

"""Real Chromium first-turn starters with the production authenticated controller.

Disposable local journals; scripted model only. A click/focus is not a turn,
provider request, approval or external action. No actual microphone/audio.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_offline_owner import LocalModel
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


NORMAL_DRAFT = "Draft a note to Sam about tomorrow's workshop. Just draft it; don't send it."
EDIT = "Help me compare a quiet weekend with a busy weekend."
MODEL_REPLY = "We can compare how much energy and time each plan takes."
PRIVATE = "FIXTURE_ONLY_SAVED_CONTEXT_NOT_FOR_STARTERS"


def setup(directory, *, offline=False, reminders=True):
    store = Store(directory / "pilot.sqlite3")
    store.register("owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth")
    store.set_provisioned("owner", verified=True)
    with store.db() as db:
        db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
    store.remember("owner", "fixture-work", PRIVATE, "fixture-memory")
    model = LocalModel()
    model.plan = {"reply": MODEL_REPLY, "action": None}
    pilot = build_owner_pilot({"state_directory": str(directory)}, store, model, "owner", daily_model_calls=20, allow_local_only=True, offline=offline)
    if not reminders:
        pilot.local_reminders_enabled = False
    return store, model, pilot


def journal(store):
    with store.read_db() as db:
        return {
            "messages": db.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
            "tasks": db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
            "provider_usage": db.execute("SELECT COUNT(*) FROM usage WHERE provider NOT IN ('reasoning','reasoning-tokens')").fetchone()[0],
        }


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    result = {"evidence": "actual Chromium + authenticated local BrowserVoiceLab; scripted model; no carrier/audio", "stages": []}
    with TemporaryDirectory(prefix="vance-first-turn-fixture-") as folder:
        directory = Path(folder)
        (directory / "normal").mkdir()
        (directory / "offline").mkdir()
        store, model, pilot = setup(directory / "normal")
        offline_store, offline_model, offline_pilot = setup(directory / "offline", offline=True, reminders=False)
        try:
            with (patch("requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")) as outbound,
                  browser(chrome, output, profile_prefix="vance-first-turn-chrome-") as (rpc, js, click, screenshot)):
                def enter(lab):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"), seconds=20)
                    if js("!document.getElementById('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js("document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))")
                    until(lambda: js("!document.getElementById('studio-starters').hidden&&document.querySelectorAll('#studio-starter-list button').length===3"), seconds=15)
                    assert js("document.getElementById('thread').childElementCount===0&&document.getElementById('studio-starters').parentElement!==document.getElementById('thread')")
                    assert not js(f"document.getElementById('studio-starters').textContent.includes({json.dumps(PRIVATE)})")

                def titles():
                    return js("Array.from(document.querySelectorAll('#studio-starter-list strong')).map(x=>x.textContent)")

                def clear_composer():
                    js("document.getElementById('text').value='';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))")
                    until(lambda: js("!document.getElementById('studio-starters').hidden"))

                def send(text):
                    until(lambda: js("!document.getElementById('send').disabled"))
                    js(f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))")
                    click("#send")

                def left():
                    click("#leave")
                    until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
                    assert js("document.getElementById('studio-starters').hidden&&document.getElementById('studio-starter-list').childElementCount===0&&document.getElementById('text').value===''&&document.getElementById('thread').childElementCount===0")

                with room(pilot, lifetime=180) as lab:
                    enter(lab)
                    assert titles() == ["Think it through", "Draft a message", "Make a reminder"], titles()
                    baseline = journal(store)
                    assert not model.calls
                    screenshot("first-turn-desktop")
                    # Actual native keyboard activation on the desktop, with
                    # exact event/focus/turn diagnostics preserved on failure.
                    rpc("Page.bringToFront")
                    js("window.keyboardTrace=[];for(const type of ['keydown','keyup','click','submit'])document.addEventListener(type,event=>window.keyboardTrace.push({type,key:event.key||null,target:event.target.id||event.target.className,prevented:event.defaultPrevented}),true);document.querySelector('#studio-starter-list button:nth-child(2)').focus()")
                    assert js("document.activeElement===document.querySelector('#studio-starter-list button:nth-child(2)')&&document.hasFocus()"), "keyboard focus not established"
                    rpc("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", text="\r", unmodifiedText="\r", windowsVirtualKeyCode=13, nativeVirtualKeyCode=13)
                    rpc("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13, nativeVirtualKeyCode=13)
                    try:
                        until(lambda: js(f"document.getElementById('text').value==={json.dumps(NORMAL_DRAFT)}&&document.activeElement.id==='text'&&document.getElementById('studio-starters').hidden"))
                    finally:
                        result["keyboard_trace"] = js("({events:window.keyboardTrace,active:document.activeElement.id||document.activeElement.className,value:document.getElementById('text').value,hidden:document.getElementById('studio-starters').hidden,thread:document.getElementById('thread').childElementCount})")
                        result["keyboard_journal_unchanged"] = journal(store) == baseline
                        result["keyboard_model_calls"] = len(model.calls)
                    assert journal(store) == baseline and not model.calls
                    assert js("document.getElementById('thread').childElementCount===0")
                    clear_composer()
                    rpc("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
                    rpc("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
                    until(lambda: js("matchMedia('(prefers-reduced-motion: reduce)').matches&&innerWidth===390"))
                    bounds = js("(()=>{const p=document.getElementById('studio-starters'),cards=[...p.querySelectorAll('button')],r=p.getBoundingClientRect();return {width:r.width,height:r.height,scroll:p.scrollHeight,client:p.clientHeight,all:cards.every(b=>{const x=b.getBoundingClientRect();return x.width>40&&x.height>=44&&x.left>=r.left&&x.right<=r.right&&x.top>=r.top&&x.bottom<=r.bottom}),transition: getComputedStyle(cards[0]).transitionDuration,composer:document.getElementById('text').getBoundingClientRect().bottom,viewport:innerHeight};})()")
                    assert bounds["all"] and bounds["scroll"] <= bounds["client"] + 1 and bounds["transition"] == "0s", bounds
                    screenshot("first-turn-mobile-reduced-motion")
                    click("#studio-starter-list button:nth-child(2)")
                    until(lambda: js(f"document.getElementById('text').value==={json.dumps(NORMAL_DRAFT)}&&document.activeElement.id==='text'&&document.getElementById('studio-starters').hidden"))
                    assert journal(store) == baseline and not model.calls
                    assert js("document.getElementById('thread').childElementCount===0")
                    screenshot("first-turn-editable-filled")
                    # Even a direct click on a stale hidden card cannot erase typing.
                    js("window.staleStarter=document.querySelector('#studio-starter-list button');document.getElementById('text').value='Keep this unsent';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}));window.staleStarter.click()")
                    assert js("document.getElementById('text').value==='Keep this unsent'")
                    clear_composer()
                    click("#studio-starter-list button:first-child")
                    assert journal(store) == baseline and not model.calls
                    send(EDIT)
                    until(lambda: js(f"document.getElementById('thread').textContent.includes({json.dumps(MODEL_REPLY)})"), seconds=20)
                    assert len(model.calls) == 1 and model.calls[0]["history"][-1]["content"] == EDIT
                    assert journal(store)["tasks"] == baseline["tasks"] and journal(store)["provider_usage"] == 0
                    assert js("document.getElementById('studio-starters').hidden&&document.getElementById('studio-starter-list').childElementCount===0")
                    send("Company on habitat")
                    until(lambda: js("document.getElementById('company-state').textContent.includes('habitat')"), seconds=20)
                    assert js("document.getElementById('studio-starters').hidden&&document.getElementById('studio-starter-list').childElementCount===0")
                    result["stages"].append("authenticated normal + desktop/mobile keyboard + editable only + actual edited model turn + retired context transition")
                    left()

                rpc("Emulation.setDeviceMetricsOverride", width=1440, height=1100, deviceScaleFactor=1, mobile=False)
                with room(pilot, lifetime=180) as lab:
                    enter(lab)
                    assert titles() == ["Keep me company", "Play a short game", "Private session"], titles()
                    baseline = journal(store)
                    count = len(model.calls)
                    screenshot("first-turn-private-company")
                    click("#studio-starter-list button:nth-child(2)")
                    assert js("document.getElementById('text').value==='Short game'&&document.activeElement.id==='text'")
                    assert journal(store) == baseline and len(model.calls) == count
                    clear_composer()
                    js("window.staleStarter=document.querySelector('#studio-starter-list button')")
                    click("#priority")
                    assert js("document.getElementById('studio-starters').hidden&&document.getElementById('studio-starter-list').childElementCount===0")
                    js("window.staleStarter.click()")
                    assert js("document.getElementById('text').value===''"), "stale click survived immediate priority mute"
                    until(lambda: js("/muted|paused/i.test(document.getElementById('status').textContent)"))
                    assert len(model.calls) == count and journal(store)["tasks"] == baseline["tasks"]
                    result["stages"].append("fresh private scope + static local examples + priority mute immediate retirement + stale click rejection")
                    left()

                with room(offline_pilot, lifetime=180) as lab:
                    enter(lab)
                    assert titles() == ["Think it through", "Draft a message", "Check the time"], titles()
                    assert js("document.getElementById('studio-account-note').textContent.includes('offline')")
                    baseline = journal(offline_store)
                    click("#studio-starter-list button:last-child")
                    assert js("document.getElementById('text').value==='What time is it?'")
                    assert journal(offline_store) == baseline and not offline_model.calls
                    screenshot("first-turn-offline-clock-fallback")
                    left()
                    result["stages"].append("offline no-reminder fallback + local clock editable only + session exit")
                outbound.assert_not_called()
                result["provider_requests"] = 0
                result["passed"] = True
        finally:
            pilot.close()
            offline_pilot.close()
            (output / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)

"""Actual owner Studio quick-action shortcuts, no model/provider effects."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel
from test_voice_studio_company_word_game import crew_room
from test_voice_studio_first_turn import setup, PRIVATE
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaQuick={out:[],interruptions:[]};
window.WebSocket=class extends Native{constructor(...args){super(...args);this.addEventListener('message',({data})=>{if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='interrupted')qaQuick.interruptions.push(v.generation);}});}send(data){if(typeof data==='string')qaQuick.out.push(JSON.parse(data).type);return super.send(data);}};})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {"complete": False, "spend": 0, "stages": []}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    def journal(store):
        names = (
            "messages",
            "local_voice_turns",
            "normal_turns",
            "company_turns",
            "tasks",
            "studio_reminders",
            "studio_local_checklist",
            "memories",
            "schedules",
            "usage",
            "activity",
        )
        with store.read_db() as db:
            return {
                name: [tuple(row) for row in db.execute(f"SELECT * FROM {name} ORDER BY rowid")]
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
                else []
                for name in names
            }

    with TemporaryDirectory(prefix="vance-quick-actions-fixture-") as folder:
        directory = Path(folder)
        (directory / "normal").mkdir()
        (directory / "offline").mkdir()
        store, model, pilot = setup(directory / "normal")
        offline_store, offline_model, offline = setup(directory / "offline", offline=True)
        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected provider request")
                ) as external,
                browser(chrome, output, profile_prefix="vance-quick-actions-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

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
                    until(lambda: js("!el('send').disabled"))
                    if eligible:
                        until(lambda: js("!el('studio-quick-actions').disabled"))
                    else:
                        assert blocked()

                def blocked():
                    return js(
                        "el('studio-quick-actions').disabled&&el('studio-quick-actions-tray').hidden&&!el('studio-quick-actions-search').value&&el('studio-quick-actions-list').childElementCount===0"
                    )

                def opened():
                    return js(
                        "!el('studio-quick-actions-tray').hidden&&el('studio-quick-actions').getAttribute('aria-expanded')==='true'"
                    )

                def ids():
                    return js(
                        "[...el('studio-quick-actions-list').querySelectorAll('button')].map(b=>b.dataset.quickAction)"
                    )

                def filter_text(value):
                    js(
                        f"el('studio-quick-actions-search').value={json.dumps(value)};el('studio-quick-actions-search').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )

                def composer(value):
                    js(
                        f"el('text').value={json.dumps(value)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )

                def key(key, code, vk, modifiers=0, text=None):
                    common = {
                        "key": key,
                        "code": code,
                        "windowsVirtualKeyCode": vk,
                        "nativeVirtualKeyCode": vk,
                        "modifiers": modifiers,
                    }
                    rpc(
                        "Input.dispatchKeyEvent",
                        type="keyDown" if text else "rawKeyDown",
                        **common,
                        **({"text": text} if text else {}),
                    )
                    rpc("Input.dispatchKeyEvent", type="keyUp", **common)

                def launch():
                    if not opened():
                        click("#studio-quick-actions")
                    assert opened() and js("document.activeElement===el('studio-quick-actions-search')")

                def pointer(selector):
                    x, y = js(
                        f"(()=>{{const e=document.querySelector({json.dumps(selector)});e.scrollIntoView({{block:'center'}});const r=e.getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2];}})()"
                    )
                    rpc(
                        "Input.dispatchMouseEvent",
                        type="mousePressed",
                        button="left",
                        buttons=1,
                        x=x,
                        y=y,
                        clickCount=1,
                    )
                    rpc(
                        "Input.dispatchMouseEvent",
                        type="mouseReleased",
                        button="left",
                        buttons=0,
                        x=x,
                        y=y,
                        clickCount=1,
                    )

                def choose(name, target):
                    launch()
                    assert name in ids(), (name, ids())
                    click(f'[data-quick-action="{name}"]')
                    assert not opened() and js(f"document.activeElement===el({json.dumps(target)})")

                def send(lab, text, expected):
                    until(lambda: js("!el('send').disabled"))
                    composer(text)
                    click("#send")
                    until(
                        lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})"), seconds=20
                    )
                    until(
                        lambda: (
                            lab.session is not None and lab.session.reply is None and not lab.session.busy
                        ),
                        seconds=20,
                    )

                def leave():
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                    assert blocked()

                with room(pilot) as lab:
                    enter(lab)
                    before = journal(store)
                    wire = js("qaQuick.out.length")
                    launch()
                    normal_shortcuts = len(ids())
                    assert {
                        "checklist",
                        "reminder",
                        "reminders",
                        "activity",
                        "connections",
                        "voice",
                        "style",
                        "company",
                        "draft-message",
                        "gear-speeds",
                        "time",
                        "personal-company",
                    } <= set(ids())
                    assert not {"calendar", "tasks", "todo", "letter", "game"} & set(ids())
                    assert not js(
                        f"el('studio-quick-actions-list').textContent.includes({json.dumps(PRIVATE)})"
                    )
                    screenshot("quick-actions-desktop")
                    js("window.retiredQuickControl=document.querySelector('[data-quick-action=reminder]')")
                    filter_text("checklist & plan")
                    assert ids() == ["checklist"]
                    js("window.retiredQuickControl.click()")
                    assert opened() and js("el('studio-reminder-entry-panel').hidden")
                    # Native keyboard moves between search/results and opens only the selected control.
                    rpc("Page.bringToFront")
                    key("ArrowDown", "ArrowDown", 40)
                    assert js("document.activeElement.dataset.quickAction==='checklist'")
                    key("ArrowUp", "ArrowUp", 38)
                    assert js("document.activeElement===el('studio-quick-actions-search')")
                    key("Enter", "Enter", 13, text="\r")
                    until(lambda: js("document.activeElement===el('studio-local-checklist-open')"))
                    assert not opened() and js(
                        "el('studio-local-checklist-open').getAttribute('aria-expanded')==='false'"
                    )
                    choose("reminder", "studio-reminder-new")
                    assert js("el('studio-reminder-entry-panel').hidden")
                    choose("connections", "studio-connection-search")
                    assert js("el('studio-read-connections').open&&el('studio-connection-search').value===''")
                    choose("activity", "studio-work-heading")
                    choose("gear-speeds", "text")
                    assert js(
                        "el('text').value==='How fast does the A5 carrier turn if the sun gear spins at 60 rpm?'&&el('thread').childElementCount===0"
                    )
                    composer("")
                    choose("draft-message", "text")
                    assert js(
                        "el('text').value==='Help me draft a message. Do not send anything.'&&el('thread').childElementCount===0"
                    )
                    composer("Unsent owner draft — preserve me")
                    js("el('text').focus();el('text').setSelectionRange(5,10)")
                    key("k", "KeyK", 75, modifiers=2)
                    until(opened)
                    assert not {"draft-message", "gear-speeds", "time", "personal-company"} & set(ids())
                    filter_text("not a real action <img src=x>")
                    assert not ids() and js(
                        "!el('studio-quick-actions-empty').hidden&&!el('studio-quick-actions-list').querySelector('img,script')"
                    )
                    key("Escape", "Escape", 27)
                    assert not opened() and js(
                        "document.activeElement===el('text')&&el('text').selectionStart===5&&el('text').selectionEnd===10&&el('text').value==='Unsent owner draft — preserve me'&&el('studio-quick-actions-search').value===''"
                    )
                    assert journal(store) == before
                    wire_types = js(f"qaQuick.out.slice({wire})")
                    assert set(wire_types) <= {"studio-state", "studio-reminders"}, wire_types
                    mark(
                        "normal-discovery-native-keyboard-no-action-or-storage-composer-preserved",
                        normal_shortcuts=normal_shortcuts,
                        navigation_wire_types=sorted(set(wire_types)),
                    )

                    # Opening an actual reminder editor is a separate explicit action, and navigation does not reset it.
                    choose("reminder", "studio-reminder-new")
                    click("#studio-reminder-new")
                    js(
                        "el('studio-reminder-entry-panel').querySelector('textarea').value='Unsubmitted reminder draft'"
                    )
                    choose("activity", "studio-work-heading")
                    assert js(
                        "!el('studio-reminder-entry-panel').hidden&&el('studio-reminder-entry-panel').querySelector('textarea').value==='Unsubmitted reminder draft'"
                    )
                    click("#studio-reminder-new")
                    composer("")
                    send(lab, "What time is it?", "What time is it?")
                    until(lambda: js("!el('studio-quick-actions').disabled"))
                    assert js("el('thread').childElementCount>0&&el('studio-starters').hidden")
                    launch()
                    composer("What time is it?")
                    js(
                        "el('send').click();document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true,cancelable:true}))"
                    )
                    assert blocked()
                    until(
                        lambda: lab.session is not None and lab.session.reply is None and not lab.session.busy
                    )
                    until(lambda: js("!el('studio-quick-actions').disabled"))
                    mark("existing-draft-preserved-persistent-after-first-turn-live-busy-retirement")

                    # A real exact local review is separate from the launcher. Do not approve or schedule it.
                    choose("reminder", "studio-reminder-new")
                    click("#studio-reminder-new")
                    js(
                        "(()=>{const p=el('studio-reminder-entry-panel'),d=p.querySelector('input[type=date]'),t=p.querySelector('input[type=time]'),v=p.querySelector('textarea');d.value=new Date(Date.now()+86400000).toISOString().slice(0,10);t.value='09:00';v.value='Fixture reminder not authorized';for(const x of [d,t,v])x.dispatchEvent(new Event('input',{bubbles:true}));[...p.querySelectorAll('button')].find(b=>b.textContent==='Check time').click();})()"
                    )
                    until(
                        lambda: js(
                            "[...el('studio-reminder-entry-panel').querySelectorAll('button')].some(b=>b.textContent==='Request exact review'&&!b.disabled)"
                        )
                    )
                    js(
                        "[...el('studio-reminder-entry-panel').querySelectorAll('button')].find(b=>b.textContent==='Request exact review').click()"
                    )
                    until(
                        lambda: js(
                            "[...el('studio-action-region').querySelectorAll('button')].some(b=>b.textContent==='Approve exact action'&&!b.disabled)"
                        ),
                        seconds=20,
                    )
                    until(blocked)
                    js(
                        "document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true,cancelable:true}))"
                    )
                    assert blocked()
                    js(
                        "[...el('studio-action-region').querySelectorAll('button')].find(b=>b.textContent==='Cancel action').click()"
                    )
                    until(lambda: js("!el('studio-quick-actions').disabled"), seconds=20)
                    assert journal(store)["studio_reminders"] == before["studio_reminders"]
                    mark("real-proposed-action-excludes-launcher-cancelled-no-scheduled-effect")

                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=320,
                        height=568,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    pointer("#studio-quick-actions")
                    assert opened() and js("document.activeElement===el('studio-quick-actions-search')")
                    geometry = js(
                        "(()=>{const tray=el('studio-quick-actions-tray').getBoundingClientRect(),trigger=el('studio-quick-actions').getBoundingClientRect(),rows=[...el('studio-quick-actions-list').querySelectorAll('button')].map(b=>b.getBoundingClientRect());return {trayWidth:tray.width,triggerHeight:trigger.height,rowMinHeight:Math.min(...rows.map(r=>r.height)),inside:rows.every(r=>r.left>=tray.left&&r.right<=tray.right),overflow:document.documentElement.scrollWidth>innerWidth};})()"
                    )
                    assert (
                        geometry["triggerHeight"] >= 44
                        and geometry["rowMinHeight"] >= 44
                        and geometry["inside"]
                        and not geometry["overflow"]
                    ), geometry
                    screenshot("quick-actions-mobile")
                    filter_text("voice")
                    assert "voice" in ids()
                    screenshot("quick-actions-mobile-filter")
                    pointer('[data-quick-action="voice"]')
                    assert not opened() and js(
                        "el('voice').closest('details').open&&document.activeElement===el('voice').closest('details').querySelector('summary')"
                    )
                    rpc("Emulation.clearDeviceMetricsOverride")
                    mark("320px-mobile-search-touch-targets-and-focus", mobile=geometry)
                    leave()

                with room(offline) as lab:
                    enter(lab)
                    assert js("studioOwnerOffline===true")
                    before = journal(offline_store)
                    launch()
                    assert {"checklist", "reminder", "activity", "personal-company", "time", "gear-speeds"} <= set(
                        ids()
                    ) and not {"connections", "calendar", "tasks", "todo", "lead", "briefing"} & set(ids())
                    screenshot("quick-actions-offline")
                    choose("checklist", "studio-local-checklist-open")
                    assert journal(offline_store) == before
                    choose("gear-speeds", "text")
                    send(lab, js("el('text').value"), "carrier turns at 15 rpm")
                    send(lab, "Company on personal", "Company is on in personal")
                    until(lambda: js("!el('studio-quick-actions').disabled"), seconds=20)
                    launch()
                    assert {"company", "company-chat", "voice", "style"} <= set(ids()) and not {
                        "activity",
                        "connections",
                        "checklist",
                        "reminder",
                        "time",
                        "gear-speeds",
                        "personal-company",
                    } & set(ids())
                    screenshot("quick-actions-private-company")
                    click('[data-quick-action="company"]')
                    assert js("el('recall').closest('details').open")
                    until(
                        lambda: js(
                            "!el('studio-company-letter-panel').hidden&&!el('studio-word-game-panel').hidden"
                        )
                    )
                    launch()
                    assert {"letter", "game"} <= set(ids())
                    choose("letter", "studio-company-letter-start")
                    assert js("el('studio-company-letter-editor').hidden")
                    launch()
                    js("window.stalePrivateQuick=document.querySelector('[data-quick-action=company-chat]')")
                    click("#priority")
                    until(blocked)
                    js("window.stalePrivateQuick.click()")
                    assert js("el('text').value===''")
                    mark("offline-private-company-no-work-projection-priority-retirement")
                    send(lab, "Resume company", "Media controls are available again")
                    send(lab, "Company on drycrew", "Company is on in drycrew")
                    until(blocked)
                    leave()
                    mark("drycrew-negative-session-end")

                with TemporaryDirectory(prefix="vance-quick-actions-crew-") as crew_folder:
                    crew_store = Store(Path(crew_folder) / "pilot.sqlite3", clock=time.time)
                    crew_store.register_local("crew-fixture", "America/Chicago")
                    crew_model = LocalModel()
                    crew = Pilot(crew_store, reasoner=crew_model, sms_adapter=None, daily_model_calls=0)
                    try:
                        with crew_room(crew, "crew-fixture") as lab:
                            try:
                                enter(lab, eligible=False)
                                js(
                                    "document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true,cancelable:true}))"
                                )
                                assert blocked()
                                leave()
                            finally:
                                rpc("Page.navigate", url="about:blank")
                                assert lab.idle.wait(10)
                        assert not crew_model.calls
                    finally:
                        crew.close()
                    mark("independent-crew-negative")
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

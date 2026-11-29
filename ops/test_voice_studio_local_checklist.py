"""Actual authenticated normal/Offline local checklist, disposable owner only."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot import studio_reminders
from test_pilot_local_voice import Model
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
BASE = "studio-local-checklist-"
TITLE = "Synthetic checklist café <img src=x>"
EDITED = "Revised local planning item — café"
DATE = "2028-02-29"
SOURCES = [
    ROOT / "prototype/imperium/pilot" / path
    for path in (
        "studio_local_checklist.py",
        "store.py",
        "local_voice.py",
        "voice_lab/index.html",
        "voice_lab/studio.js",
        "voice_lab/voice.js",
        "voice_lab/local-checklist-panel.js",
    )
]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in SOURCES}
    report = {"complete": False, "spend": 0, "stages": [], "source_sha256": hashes}

    def mark(stage, **values):
        report["stages"].append(stage)
        report.update(values)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    mark("armed")
    with TemporaryDirectory(prefix="vance-local-checklist-") as directory:
        store = Store(Path(directory) / "pilot.sqlite3", clock=time.time)
        for owner, caller, number in (
            ("owner", "+13125550101", "+13125550102"),
            ("peer", "+13125550103", "+13125550104"),
        ):
            store.register(owner, caller, number, "123456", "America/Chicago", sms_provider="bandwidth")
            store.set_provisioned(owner, verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
            now = time.time()
            db.execute(
                "INSERT INTO studio_local_checklist VALUES(?,?,1,?,NULL,'open',?,?,NULL)",
                ("peer", "f" * 32, "Separate peer checklist", now, now),
            )
        store.remember(
            "owner", "saved interest", "Independent fixture fact", "explicit-fixture", owner_explicit=True
        )
        future = store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": {}},
            "future-independent-fixture",
            due=time.time() + 3600,
        )
        model = Model()
        normal = build_owner_pilot(
            {"state_directory": directory}, store, model, "owner", allow_local_only=True, daily_model_calls=10
        )
        offline = build_owner_pilot(
            {"state_directory": directory},
            store,
            model,
            "owner",
            allow_local_only=True,
            offline=True,
            daily_model_calls=10,
        )
        studio_reminders.initialize(store)

        def read(sql, args=()):
            with store.read_db() as db:
                return [tuple(r) for r in db.execute(sql, args)]

        def rows():
            return read(
                "SELECT id,revision,title,due_date,state FROM studio_local_checklist WHERE account_id='owner'"
            )

        def untouched():
            return (
                store.task(future),
                read("SELECT * FROM memories"),
                read("SELECT * FROM studio_local_checklist WHERE account_id='peer'"),
                read("SELECT count(*) FROM studio_reminders"),
                read("SELECT count(*) FROM schedules"),
            )

        baseline = untouched()
        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected provider call")
                ) as outbound,
                browser(chrome, output, profile_prefix="vance-local-checklist-chrome-") as (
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
                    js("""el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));
                        window.checklistFrames=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type?.startsWith('studio-local-checklist-'))checklistFrames.push(v);}catch{}});
                        const section=el('studio-local-checklist').closest('details');if(section)section.open=true;true""")
                    until(
                        lambda: js(
                            "!el('studio-local-checklist').hidden&&!el('studio-local-checklist-open').disabled"
                        ),
                        seconds=12,
                    )

                def show():
                    click("#" + BASE + "open")
                    until(
                        lambda: js("!!el('studio-local-checklist-new')&&checklistFrames.at(-1)?.view"),
                        seconds=10,
                    )
                    return js("checklistFrames.at(-1).view")

                def draft(title, due):
                    for field, value in (("title", title), ("due", due or "")):
                        js(
                            f"el('{BASE + field}').value={json.dumps(value)};el('{BASE + field}').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                        )

                def preview(operation, *, editor=False):
                    if editor:
                        click("#" + BASE + "preview")
                    until(lambda: js(f"!!el('{BASE}confirm')&&!el('{BASE}confirm').disabled"), seconds=10)
                    review = js("checklistFrames.at(-1).review")
                    assert review["operation"] == operation
                    return review

                def choose(label):
                    target = f"Array.from(el('{BASE}body').querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)})"
                    until(lambda: js(f"!!{target}&&!{target}.disabled"), seconds=8)
                    js(f"{target}.click();true")

                def confirm(expected):
                    click("#" + BASE + "confirm")
                    until(
                        lambda: js(
                            f"checklistFrames.at(-1)?.result?.status==={json.dumps(expected)}&&el('{BASE}body').hidden"
                        ),
                        seconds=10,
                    )
                    return js("checklistFrames.at(-1).result")

                def stale(review, request="b" * 24):
                    frame = {
                        "type": BASE + "confirm",
                        "request": request,
                        "scope": review["scope"],
                        "generation": review["generation"],
                        "token": review["token"],
                        "confirmed": True,
                    }
                    js(f"send({json.dumps(frame)});true")
                    until(
                        lambda: js(
                            f"checklistFrames.some(v=>v.request==={json.dumps(request)}&&v.result?.status==='unavailable')"
                        ),
                        seconds=8,
                    )

                def leave():
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=12)

                with room(normal) as lab:
                    enter(lab)
                    js("el('text').value='Unsent independent draft';true")
                    assert show()["items"] == []
                    click("#" + BASE + "new")
                    draft(TITLE, DATE)
                    cancelled = preview("create", editor=True)
                    assert not rows() and cancelled["after"]["title"] == TITLE
                    click("#" + BASE + "cancel")
                    stale(cancelled)
                    assert not rows()
                    show()
                    click("#" + BASE + "new")
                    draft(TITLE, DATE)
                    preview("create", editor=True)
                    shot("01-exact-checklist-create-review")
                    saved = confirm("created")
                    assert rows() == [(saved["id"], 1, TITLE, DATE, "open")]
                    assert untouched() == baseline and len(model.contexts) == 0
                    assert js("el('text').value==='Unsent independent draft'")
                    mark("exact-reviewed-create-cancel-replay-no-work-mutation")

                    view = show()
                    item = view["items"][0]
                    assert item["title"] == TITLE and item["provenance"] == "owner-entered-local"
                    assert js(
                        f"el('{BASE}body').textContent.includes({json.dumps(TITLE)})&&!el('{BASE}body').querySelector('img,script')"
                    )
                    choose("Edit exact item")
                    draft(EDITED, None)
                    edited = preview("replace", editor=True)
                    assert edited["before"]["digest"] == item["digest"] and edited["after"]["title"] == EDITED
                    assert rows()[0][1] == 1
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js(f"el('{BASE}confirm').scrollIntoView({{block:'center'}});true")
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    shot("02-mobile-exact-checklist-edit")
                    changed = confirm("replaced")
                    assert changed["id"] == saved["id"] and rows() == [(saved["id"], 2, EDITED, None, "open")]
                    rpc("Emulation.clearDeviceMetricsOverride")
                    show()
                    choose("Review mark complete")
                    preview("complete")
                    confirm("completed")
                    assert rows()[0][1:] == (3, EDITED, None, "completed")
                    show()
                    choose("Review reopen")
                    preview("reopen")
                    confirm("reopened")
                    assert rows()[0][1:] == (4, EDITED, None, "open")
                    assert untouched() == baseline and len(model.contexts) == 0
                    mark("literal-edit-complete-reopen-exact-revision-mobile")

                    show()
                    choose("Review delete")
                    deletion = preview("delete")
                    js(
                        "el('text').value='Company on workshop';el('text').dispatchEvent(new Event('input',{bubbles:true}));true"
                    )
                    click("#send")
                    until(
                        lambda: js(
                            "el('studio-local-checklist').hidden&&el('studio-local-checklist-body').hidden"
                        ),
                        seconds=10,
                    )
                    stale(deletion, "c" * 24)
                    assert rows()[0][1:] == (4, EDITED, None, "open")
                    js(
                        "el('text').value='Company off';el('text').dispatchEvent(new Event('input',{bubbles:true}));true"
                    )
                    click("#send")
                    until(
                        lambda: js(
                            "!el('studio-local-checklist').hidden&&!el('studio-local-checklist-open').disabled"
                        ),
                        seconds=10,
                    )
                    leave()
                    mark("private-stale-delete-refused")

                with room(offline) as lab:
                    enter(lab)
                    view = show()
                    assert view["open_count"] == 1 and view["completed_count"] == 0
                    assert view["items"][0]["title"] == EDITED
                    shot("03-offline-checklist")
                    choose("Review delete")
                    preview("delete")
                    confirm("deleted")
                    assert not rows()
                    assert untouched() == baseline and len(model.contexts) == 0 and not outbound.call_count
                    leave()
                    mark("offline-rejoin-and-exact-reviewed-delete")
        finally:
            normal.close()
            offline.close()
    markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
    assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
    assert hashes == {p.name: sha256(p.read_bytes()).hexdigest() for p in SOURCES}
    mark(
        "closed",
        complete=True,
        strict_browser_closed=True,
        source_unchanged=True,
        model_calls=0,
        provider_calls=0,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))

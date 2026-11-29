"""Actual local reference shelf CRUD, normal/offline owner and isolated recall."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_local_voice import Model
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
BASE = "studio-reference-shelf-"
TITLE = "Observatory reference"
SOURCE = "Disposable owner notebook"
TEXT = "Reference marker café <img src=x> <script>literal</script>."
UPDATED = "Revised telescope marker with exact Unicode café."
LONG_TITLE = "Observatory-" + "A" * 90
LONG_SOURCE = "Synthetic-" + "B" * 100
SOURCES = (
    "ops/test_voice_studio_reference_shelf.py",
    *(
        ("prototype/imperium/pilot/" + name)
        for name in (
            "studio_reference_shelf.py",
            "store.py",
            "local_voice.py",
            "voice_lab/index.html",
            "voice_lab/reference-shelf-panel.js",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
            "voice_lab/studio.css",
        )
    ),
)


def hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "stages": [],
        "source_sha256": hashes(),
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    try:
        with TemporaryDirectory(prefix="vance-shelf-fixture-") as directory:
            store = Store(Path(directory) / "pilot.sqlite3", clock=time.time)
            for owner, caller, number in [
                ("owner", "+13125550101", "+13125550102"),
                ("peer", "+13125550103", "+13125550104"),
            ]:
                store.register(owner, caller, number, "123456", "America/Chicago", sms_provider="bandwidth")
                store.set_provisioned(owner, verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1")
                db.execute(
                    "INSERT INTO studio_reference_notes VALUES(?,?,1,?,?,?,?)",
                    ("peer", "a" * 32, "Peer note", "Separate peer", "Peer private fixture", time.time()),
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
                {"state_directory": directory},
                store,
                model,
                "owner",
                allow_local_only=True,
                daily_model_calls=10,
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

            def read(sql, args=()):
                with store.read_db() as db:
                    return [tuple(r) for r in db.execute(sql, args)]

            def owner_notes():
                return read(
                    "SELECT id,revision,title,source_label,text FROM studio_reference_notes WHERE account_id='owner'"
                )

            baseline = (store.task(future), read("SELECT * FROM memories"))
            try:
                with (
                    patch(
                        "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
                    ) as outbound,
                    browser(chrome, output, profile_prefix="vance-reference-shelf-chrome-") as (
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
                        js(
                            "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.shelfFrames=[];ws.addEventListener('message',e=>{try{let v=JSON.parse(e.data);if(v.type.startsWith('studio-reference-shelf-'))shelfFrames.push(v)}catch{}});el('studio-reference-shelf').closest('details').open=true;true"
                        )
                        until(
                            lambda: js(
                                "!el('studio-reference-shelf').hidden&&!el('studio-reference-shelf-open').disabled"
                            ),
                            seconds=12,
                        )

                    def show():
                        click("#" + BASE + "open")
                        until(lambda: js("!!el('studio-reference-shelf-query')"), seconds=8)
                        return js("shelfFrames.at(-1).view")

                    def draft(title, source, text):
                        for field, val in [("title", title), ("source", source), ("text", text)]:
                            js(
                                f"el('{BASE + field}').value={json.dumps(val)};el('{BASE + field}').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                            )

                    def preview(operation):
                        if operation != "delete":
                            click("#" + BASE + "preview")
                        until(
                            lambda: js(
                                "!!el('studio-reference-shelf-confirm')&&!el('studio-reference-shelf-confirm').disabled"
                            ),
                            seconds=8,
                        )
                        review = js("shelfFrames.at(-1).review")
                        assert review["operation"] == operation
                        return review

                    def confirm(message):
                        click("#" + BASE + "confirm")
                        until(
                            lambda: js(f"el('{BASE}status').textContent==={json.dumps(message)}"), seconds=10
                        )
                        return js("shelfFrames.at(-1).result")

                    def search(q):
                        js(f"el('{BASE}query').value={json.dumps(q)};true")
                        click("#" + BASE + "search")
                        until(
                            lambda: js(
                                f"shelfFrames.at(-1)?.view?.query==={json.dumps(q)}&&!!el('{BASE}list')"
                            ),
                            seconds=10,
                        )
                        return js("shelfFrames.at(-1).view")

                    def open_note():
                        click("#" + BASE + "list li button")
                        until(lambda: js(f"!!el('{BASE}replace')&&shelfFrames.at(-1)?.view?.note"), seconds=8)
                        return js("shelfFrames.at(-1).view.note")

                    def send_text(text, answer="A fixture conversational answer."):
                        model.plan = {"reply": answer, "action": None}
                        js(
                            f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                        )
                        click("#send")
                        until(lambda: js("!pending&&!el('send').disabled"), seconds=20)

                    def leave():
                        click("#leave")
                        until(
                            lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=10
                        )

                    with room(normal) as lab:
                        enter(lab)
                        js("el('text').value='Unsent independent draft';true")
                        assert show()["notes"] == []
                        click("#" + BASE + "new")
                        draft(TITLE, SOURCE, TEXT)
                        review = preview("create")
                        assert review["after"]["text"] == TEXT and owner_notes() == []
                        click("#" + BASE + "cancel")
                        js(
                            f"send({{type:'{BASE}confirm',request:'{'a' * 24}',scope:{review['scope']},generation:{review['generation']},token:{json.dumps(review['token'])},confirmed:true}});true"
                        )
                        until(lambda: js("shelfFrames.at(-1)?.result?.status==='unavailable'"), seconds=8)
                        assert owner_notes() == []
                        show()
                        click("#" + BASE + "new")
                        draft(TITLE, SOURCE, TEXT)
                        preview("create")
                        shot("01-exact-save-review")
                        saved = confirm("Reference note saved locally.")
                        assert saved["status"] == "created" and owner_notes() == [
                            (saved["id"], 1, TITLE, SOURCE, TEXT)
                        ]
                        assert js("el('text').value==='Unsent independent draft'")
                        assert len(model.contexts) == 0 and baseline == (
                            store.task(future),
                            read("SELECT * FROM memories"),
                        )
                        mark("separate-reviewed-save-cancel-replay-no-work-model-or-composer-change")
                        listing = show()
                        assert (
                            len(listing["notes"]) == 1
                            and "text" not in listing["notes"][0]
                            and "source_label" not in listing["notes"][0]
                        )
                        by_title = search("Observatory")
                        assert by_title["notes"][0]["snippet"] == ""
                        by_content = search("café")
                        assert "café" in by_content["notes"][0]["snippet"]
                        original = open_note()
                        assert (
                            original["text"] == TEXT and original["provenance"] == "owner-provided-unverified"
                        )
                        assert js(
                            f"el('{BASE}body').textContent.includes({json.dumps(TEXT)})&&!el('{BASE}body').querySelector('img,script')"
                        )
                        click("#" + BASE + "replace")
                        draft(LONG_TITLE, LONG_SOURCE, UPDATED)
                        replacement = preview("replace")
                        assert (
                            replacement["before"]["digest"] == original["digest"]
                            and replacement["after"]["text"] == UPDATED
                        )
                        assert owner_notes()[0][1] == 1
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            mobile=False,
                            deviceScaleFactor=1,
                        )
                        js(f"el('{BASE}confirm').scrollIntoView({{block:'center'}});true")
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        shot("02-mobile-exact-replacement")
                        changed = confirm("Exact reference note replaced locally.")
                        assert changed["id"] == saved["id"] and changed["digest"] != original["digest"]
                        assert owner_notes() == [(saved["id"], 2, LONG_TITLE, LONG_SOURCE, UPDATED)]
                        rpc("Emulation.clearDeviceMetricsOverride")
                        mark("literal-exact-search-revision-and-responsive-replacement")
                        show()
                        open_note()
                        click("#" + BASE + "delete")
                        deletion = preview("delete")
                        send_text("Company on workshop")
                        until(
                            lambda: js(
                                "el('studio-reference-shelf').hidden&&el('studio-reference-shelf-body').hidden"
                            ),
                            seconds=12,
                        )
                        js(
                            f"send({{type:'{BASE}confirm',request:'{'b' * 24}',scope:{deletion['scope']},generation:{deletion['generation']},token:{json.dumps(deletion['token'])},confirmed:true}});true"
                        )
                        until(lambda: js("shelfFrames.at(-1)?.result?.status==='unavailable'"), seconds=8)
                        assert owner_notes()[0][1] == 2
                        send_text("Company off")
                        until(lambda: js("!el('studio-reference-shelf').hidden"), seconds=12)
                        send_text("What might make a quiet afternoon pleasant?")
                        assert UPDATED not in json.dumps(model.contexts[-1], ensure_ascii=False, default=str)
                        assert TEXT not in json.dumps(model.contexts[-1], ensure_ascii=False, default=str)
                        leave()
                        mark("company-stale-delete-retired-and-no-automatic-model-context")
                    with room(offline) as lab:
                        enter(lab)
                        assert show()["notes"][0]["revision"] == 2
                        note = open_note()
                        assert note["text"] == UPDATED
                        shot("03-offline-reference-note")
                        click("#" + BASE + "delete")
                        preview("delete")
                        assert len(owner_notes()) == 1
                        confirm("Exact reference note deleted from the active local shelf.")
                        assert owner_notes() == []
                        assert read("SELECT text FROM studio_reference_notes WHERE account_id='peer'") == [
                            ("Peer private fixture",)
                        ]
                        assert baseline == (store.task(future), read("SELECT * FROM memories"))
                        assert not outbound.called
                        leave()
                        mark("offline-rejoin-exact-note-delete-peer-facts-and-work-preserved")
            finally:
                normal.close()
                offline.close()
        markers = [json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["after"]["active"] == 0
        assert hashes() == report["source_sha256"]
        mark("strict-browser-closure", complete=True, strict_browser_closed=True, sources_unchanged=True)
    except BaseException as exc:
        import traceback

        report["failure"] = type(exc).__name__
        report["failure_location"] = traceback.format_exc(limit=5)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        raise
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))

"""Actual authenticated Offline installed-pack catalog, source read and private bookmark restart."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot.store import Store
from test_voice_studio_habitat_reboot import ROOT, CREW_ACCOUNT, runtime
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaLibrary={in:[],out:[],ready:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='ready')qaLibrary.ready++;if(v.type==='studio-offline-library-result')qaLibrary.in.push(v);});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='studio-offline-library')qaLibrary.out.push(v);}return super.send(data);}};})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / v
        for v in (
            "studio_offline_library.py",
            "offline_geography.py",
            "offline_geography_pack.py",
            "offline_science_reference.py",
            "offline_reference_projection.py",
            "store.py",
            "local_voice.py",
            "voice_lab/offline-library-panel.js",
            "voice_lab/offline-library.css",
            "voice_lab/voice.js",
            "voice_lab/index.html",
        )
    ]
    pins = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
    exits = []
    report = {"complete": False, "spend": 0, "stages": [], "process_exits": exits, "source_sha256": pins}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-habitat-boot-") as folder:
        directory = Path(folder)
        store = Store(directory / "pilot.sqlite3", clock=time.time)
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        crew_dir = directory / "vance-habitat-boot-crew"
        crew_dir.mkdir()
        crew = Store(crew_dir / "pilot.sqlite3", clock=time.time)
        crew.register_local(CREW_ACCOUNT, "America/Chicago")

        def rows():
            with store.read_db() as db:
                return [dict(r) for r in db.execute("SELECT * FROM studio_offline_bookmarks")]

        def journal():
            with store.read_db() as db:
                return "\n".join(db.iterdump())

        def no_external():
            for s, path in ((store, directory), (crew, crew_dir)):
                assert not (path / "forbidden-attempt.log").exists()
                with s.read_db() as db:
                    assert (
                        db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                        and db.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == 0
                        and db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    )

        with browser(chrome, output, profile_prefix="vance-offline-library-chrome-") as (
            rpc,
            js,
            click,
            screenshot,
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

            def connect(url):
                rpc("Page.navigate", url="about:blank")
                until(lambda: js("location.href==='about:blank'"))
                rpc("Page.navigate", url=url)
                until(
                    lambda: js(
                        "['Private local session','Session muted'].includes(document.getElementById('studio-header-state')?.textContent)&&typeof el==='function'&&qaLibrary.ready>0"
                    ),
                    seconds=20,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js(
                    "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-offline-library-panel').closest('details').open=true"
                )
                until(lambda: js("!el('studio-room').hidden"))

            def hidden():
                return js(
                    "el('studio-offline-library-panel').hidden&&el('studio-offline-library-panel').querySelectorAll('.offline-library-pack,.offline-library-fact,.offline-library-bookmark').length===0"
                )

            def unopened():
                return js(
                    "!el('studio-offline-library-panel').hidden&&el('studio-offline-library-content').hidden&&!el('studio-offline-library-open').disabled&&el('studio-offline-library-packs').childElementCount===0"
                )

            def count():
                return js("qaLibrary.out.length")

            def open_library():
                js("el('studio-offline-library-panel').closest('details').open=true")
                until(unopened)
                n = count()
                click("#studio-offline-library-open")
                until(
                    lambda: js(
                        "qaLibrary.in.at(-1)?.result?.status==='index'&&el('studio-offline-library-packs').childElementCount===2"
                    )
                )
                assert count() == n + 1
                return js("qaLibrary.in.at(-1).result")

            def inspect(pack, topic):
                js(
                    f"el('studio-offline-library-{pack}-topic').value={json.dumps(topic)};el('studio-offline-library-{pack}-topic').dispatchEvent(new Event('change',{{bubbles:true}}))"
                )
                click(f"#studio-offline-library-{pack}-inspect")
                until(
                    lambda: js(
                        "qaLibrary.in.at(-1)?.result?.status==='inspected'&&!el('studio-offline-library-detail').hidden"
                    )
                )
                return js("qaLibrary.in.at(-1)")

            def raw(frame, expected):
                js(f"ws.send(JSON.stringify({json.dumps(frame)}))")
                until(
                    lambda: js(
                        f"qaLibrary.in.at(-1)?.request==={json.dumps(frame['request'])}&&qaLibrary.in.at(-1).result.status==={json.dumps(expected)}"
                    )
                )

            def frame(op, request, **fields):
                return {
                    "type": "studio-offline-library",
                    "operation": op,
                    "request": request,
                    "scope": js("companyScope"),
                    "generation": js("generation"),
                    **fields,
                }

            def turn(text, expected):
                until(lambda: js("!el('send').disabled"))
                js(
                    f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")
                until(
                    lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})&&!pending"),
                    seconds=15,
                )

            def leave():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()

            with runtime(directory, "owner", 0, "reference-fresh-before-loss", exits) as (url, stop):
                connect(url)
                until(unopened)
                assert count() == 0
                before = journal()
                index = open_library()
                assert journal() == before and rows() == []
                assert [(p["pack"], len(p["topics"]), p["freshness"]) for p in index["packs"]] == [
                    ("geography", 6, "within-review-window"),
                    ("science", 7, "within-review-window"),
                ]
                assert all("facts" not in t for p in index["packs"] for t in p["topics"])
                science = index["packs"][1]["topics"][0]
                assert science["topic"] == "sky-color"
                raw(
                    frame(
                        "bookmark",
                        "a" * 24,
                        pack="science",
                        topic="sky-color",
                        digest=science["digest"],
                        selected_request="b" * 24,
                    ),
                    "unavailable",
                )
                assert rows() == []
                selected = inspect("science", "sky-color")
                assert selected["result"]["record"]["facts"][0]["publisher"] == "NASA Space Place"
                assert js(
                    "el('studio-offline-library-facts').querySelectorAll('code').length===2&&el('studio-offline-library-facts').querySelectorAll('a').length===0&&el('studio-offline-library-facts').textContent.includes('Why Is the Sky Blue?')"
                )
                js("el('studio-offline-library-detail').scrollIntoView({block:'center'})")
                screenshot("offline-source-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=568,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('studio-offline-library-bookmark').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&el('studio-offline-library-bookmark').getBoundingClientRect().height>=44"
                )
                screenshot("offline-source-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                click("#studio-offline-library-bookmark")
                until(lambda: js("qaLibrary.in.at(-1)?.result?.status==='bookmarked'"))
                saved = js("qaLibrary.in.at(-1).result.bookmark")
                stored = rows()
                assert (
                    len(stored) == 1
                    and stored[0]["record_digest"] == science["digest"]
                    and set(stored[0])
                    == {"account_id", "id", "pack", "topic", "version", "label", "record_digest", "saved"}
                )
                assert selected["result"]["record"]["facts"][0]["value"] not in str(stored)
                stop()
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()
                no_external()
                mark("finite-installed-catalog-read-only-exact-source-bookmark-mobile-abrupt-loss")

            with runtime(directory, "owner", 0, "reference-fresh-reopen", exits) as (url, stop):
                connect(url)
                until(unopened)
                assert count() == 0
                view = open_library()
                assert view["bookmarks"] == [saved]
                click(f"#studio-offline-library-bookmark-read-{saved['id']}")
                until(
                    lambda: js(
                        "qaLibrary.in.at(-1)?.result?.status==='inspected'&&!el('studio-offline-library-detail').hidden"
                    )
                )
                assert js("el('studio-offline-library-title').textContent==='Sky color'")
                turn("Company on habitat", "Company is on in habitat")
                until(hidden)
                assert rows() == stored
                turn("Company off", "Company is off")
                until(unopened)
                open_library()
                inspect("geography", "japan")
                assert js(
                    "el('studio-offline-library-facts').textContent.includes('Tokyo Metropolitan Government')"
                )
                click("#priority")
                until(hidden)
                assert rows() == stored
                until(lambda: js("!el('human-recovery-resume').disabled"), seconds=15)
                click("#human-recovery-resume")
                until(unopened, seconds=15)
                assert rows() == stored
                leave()
                stop(False)
                no_external()
                mark("fresh-session-no-auto-read-private-mode-mute-and-exact-bookmark-reopen")

            with runtime(directory, "owner", 366 * 86400, "reference-expired-clock", exits) as (url, stop):
                connect(url)
                until(unopened)
                view = open_library()
                assert (
                    all(p["freshness"] == "review-expired" for p in view["packs"])
                    and view["bookmarks"][0]["status"] == "stale"
                )
                assert js(f"el('studio-offline-library-bookmark-read-{saved['id']}').disabled")
                result = inspect("science", "sky-color")["result"]
                assert (
                    result["record"]["facts"] == []
                    and result["freshness"] == "review-expired"
                    and js(
                        "el('studio-offline-library-bookmark').hidden&&el('studio-offline-library-facts').querySelectorAll('article').length===0"
                    )
                )
                js("el('studio-offline-library-detail').scrollIntoView({block:'center'})")
                screenshot("offline-review-expired")
                click(f"#studio-offline-library-bookmark-remove-{saved['id']}")
                until(lambda: js("qaLibrary.in.at(-1)?.result?.status==='removed'"))
                assert rows() == []
                raw(frame("remove", "c" * 24, id=saved["id"], digest=saved["digest"]), "changed")
                leave()
                stop(False)
                no_external()
                mark("expired-pack-no-facts-no-stale-replacement-exact-bookmark-removal")

            with runtime(directory, "normal", 0, "reference-connected-excluded", exits) as (url, stop):
                connect(url)
                assert hidden() and count() == 0
                raw(frame("index", "d" * 24), "unavailable")
                assert rows() == []
                leave()
                stop(False)
                no_external()
                mark("normal-connected-scope-excluded")

            with runtime(directory, "owner", -20 * 86400, "reference-clock-before-review", exits) as (
                url,
                stop,
            ):
                connect(url)
                until(unopened)
                view = open_library()
                assert all(p["freshness"] == "clock-before-review" for p in view["packs"])
                result = inspect("geography", "japan")["result"]
                assert result["record"]["facts"] == [] and js(
                    "el('studio-offline-library-detail-status').textContent.includes('Clock precedes pack review')"
                )
                with store.db() as db:
                    db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
                js("studioRefresh()")
                until(hidden, seconds=15)
                stop(False)
                no_external()
                mark("clock-before-review-unverified-revoke-clears")

            with runtime(crew_dir, "crew", 0, "reference-crew-excluded", exits) as (url, stop):
                connect(url)
                assert hidden() and count() == 0
                leave()
                stop(False)
                no_external()
                mark("separate-crew-excluded")
        marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(marker) == 1 and marker[0]["verified_closed"] and marker[0]["body_state"] == "completed"
        assert pins == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
        mark(
            "closed",
            complete=True,
            provider_calls=0,
            model_calls=0,
            external_tasks=0,
            browser_closed=True,
            source_pin_unchanged=True,
        )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))

"""Abrupt owned-process loss and restart of actual offline owner and dry-crew Studio.

Uses exclusively disposable synthetic accounts and journal. No provider/model/audio.
"""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from urllib.parse import urlsplit

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect as socket_connect
from websockets.sync.server import serve

from imperium.pilot.crew_mute import publish_request, read_request, request_path
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab, STUDIO_PROTOCOL
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


LIFETIME = 180
ROOT = Path(__file__).resolve().parents[1]
CREW_ACCOUNT = "crew-reboot-fixture"
CHECKLIST = "Synthetic habitat prepare a message"
PERSONAL = ("Personal family note", "Synthetic personal message\nOnly this context.")
HABITAT = ("Habitat message home", "Synthetic habitat message <literal>\n第二行")
CREW = {
    "to": "crew-contact@example.test",
    "subject": "Dry crew rehearsal",
    "body": "Synthetic private crew draft.",
}
UNSAVED = "Synthetic unsaved edit after durable save"
OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaBoot={incoming:[],outgoing:[],ready:[],checklist:[],handoff:[],states:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);qaBoot.incoming.push(v.type);if(v.type==='ready')qaBoot.ready.push({offline:v.studio?.offline===true,crew:v.priority_control===true});if(v.type==='studio-state')qaBoot.states++;if(v.type?.startsWith('studio-local-checklist-'))qaBoot.checklist.push(v);if(v.type==='studio-offline-handoff-result')qaBoot.handoff.push({status:v.result?.status});});}send(data){if(typeof data==='string'){const v=JSON.parse(data);qaBoot.outgoing.push(v.type);}return super.send(data);}};})()"""


def child(directory, mode, offset, manifest):
    directory = directory.resolve()
    if not directory.name.startswith("vance-habitat-boot-") or manifest.resolve().parent != directory:
        raise ValueError("disposable reboot fixture directory required")
    store = Store(directory / "pilot.sqlite3", clock=lambda: time.time() + offset)

    def blocked(*_args, **_kwargs):
        with (directory / "forbidden-attempt.log").open("a", encoding="ascii") as writer:
            writer.write("unexpected provider request\n")
            writer.flush()
            os.fsync(writer.fileno())
        raise AssertionError("external request forbidden")

    with patch("requests.Session.send", side_effect=blocked):
        if mode in {"owner", "normal"}:
            pilot = build_owner_pilot(
                {"state_directory": str(directory)},
                store,
                None,
                "owner",
                allow_local_only=True,
                offline=mode == "owner",
                daily_model_calls=0,
            )
        elif mode == "crew":
            pilot = Pilot(store, reasoner=None, sms_adapter=None, daily_model_calls=0)
        else:
            raise ValueError("mode")
        try:
            lab = BrowserVoiceLab(
                pilot,
                "owner" if mode in {"owner", "normal"} else CREW_ACCOUNT,
                port=0,
                lifetime=LIFETIME,
                local_reviews=True,
            )
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                temp = manifest.with_suffix(".tmp")
                with temp.open("w", encoding="utf8") as writer:
                    json.dump({"pid": os.getpid(), "url": f"{lab.origin}/#{lab.token}"}, writer)
                    writer.flush()
                    os.fsync(writer.fileno())
                os.replace(temp, manifest)
                server.serve_forever()
        finally:
            pilot.close()


@contextmanager
def runtime(directory, mode, offset, label, exits):
    manifest = directory / f"{label}.json"
    stderr = directory / f"{label}.stderr"
    # Windows venv redirectors can launch a second interpreter process. For
    # the deliberate fault, own the actual interpreter handle directly, not
    # the redirector; supply the existing venv package path explicitly.
    executable = sys._base_executable if sys.platform == "win32" else sys.executable
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, (sysconfig.get_paths()["purelib"], env.get("PYTHONPATH")))
    )
    command = [
        executable,
        str(Path(__file__).resolve()),
        "--child",
        str(directory),
        "--mode",
        mode,
        "--offset",
        str(offset),
        "--manifest",
        str(manifest),
    ]
    with stderr.open("wb") as err:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=err,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:

            def ready():
                if process.poll() is not None:
                    raise AssertionError(f"owned runtime exited before ready: {process.returncode}")
                return manifest.is_file()

            until(ready, seconds=15)
            endpoint = json.loads(manifest.read_text(encoding="utf8"))
            assert endpoint["pid"] == process.pid and endpoint["url"].startswith("http://127.0.0.1:")

            def stop(abrupt=True):
                assert process.poll() is None
                start = time.monotonic()
                process.terminate()
                code = process.wait(timeout=10)
                assert process.poll() == code and code != 0
                exits.append(
                    {
                        "label": label,
                        "abrupt_while_connected": abrupt,
                        "exit_code": code,
                        "wait_ms": round(1000 * (time.monotonic() - start), 2),
                        "pid": process.pid,
                    }
                )

            yield endpoint["url"], stop
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            manifest.unlink(missing_ok=True)


def run(chrome, output, require_immediate=False):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / v
        for v in (
            "local_voice.py",
            "offline_owner.py",
            "presence.py",
            "store.py",
            "company_controls.py",
            "crew_mute.py",
            "studio_offline_handoff.py",
            "studio_local_checklist.py",
            "voice_lab/voice.js",
            "voice_lab/offline_handoff_panel.js",
            "voice_lab/local-checklist-panel.js",
        )
    ]
    if require_immediate:
        sources.extend(
            ROOT / "prototype/imperium/pilot" / v
            for v in (
                "studio_owner_role.py",
                "studio_state.py",
                "voice_lab/index.html",
                "voice_lab/studio.js",
            )
        )
    source_hashes = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "owned_process_exits": [],
        "source_sha256": source_hashes,
        "synthetic_delayed_clock_seconds": LIFETIME + 60,
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    mark("armed-disposable-owned-runtime-roles")
    with TemporaryDirectory(prefix="vance-habitat-boot-") as folder:
        directory = Path(folder)
        store = Store(directory / "pilot.sqlite3", clock=time.time)
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        crew_directory = directory / "vance-habitat-boot-crew"
        crew_directory.mkdir()
        crew_store = Store(crew_directory / "pilot.sqlite3", clock=time.time)
        crew_store.register_local(CREW_ACCOUNT, "America/Chicago")
        future = store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": {}},
            "synthetic-independent-queued-action",
            due=time.time() + 60,
        )
        baseline = store.task(future)

        def read(sql, args=()):
            with store.read_db() as db:
                return [tuple(r) for r in db.execute(sql, args)]

        def crew_read(sql, args=()):
            with crew_store.read_db() as db:
                return [tuple(r) for r in db.execute(sql, args)]

        def integrity():
            assert read("PRAGMA integrity_check") == [("ok",)]
            assert crew_read("PRAGMA integrity_check") == [("ok",)]

        def no_external():
            assert (
                store.task(future) == baseline
                and not (directory / "forbidden-attempt.log").exists()
                and not (crew_directory / "forbidden-attempt.log").exists()
            )
            assert not read("SELECT id FROM tasks WHERE kind='action' AND id!=?", (future,))
            assert (
                not read("SELECT * FROM usage")
                and not crew_read("SELECT * FROM usage")
                and not crew_read("SELECT id FROM tasks WHERE kind='action'")
            )

        def notes():
            return read(
                "SELECT context,subject,body FROM studio_offline_handoff WHERE account_id='owner' ORDER BY context"
            )

        def checklist():
            return read("SELECT title,due_date,state FROM studio_local_checklist WHERE account_id='owner'")

        def crew_notes():
            return crew_read(
                "SELECT payload,state,review_id FROM home_drafts WHERE account_id=?", (CREW_ACCOUNT,)
            )

        def active_session(account):
            return read(
                "SELECT id,expires FROM local_voice_sessions WHERE account_id=? ORDER BY expires DESC",
                (account,),
            )

        exits = report["owned_process_exits"]
        with browser(chrome, output, profile_prefix="vance-habitat-reboot-chrome-") as (
            rpc,
            js,
            click,
            screenshot,
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

            def connect(url, muted=False):
                rpc("Page.navigate", url=url)
                until(
                    lambda: js(
                        "['Private local session','Session muted'].includes(document.getElementById('studio-header-state')?.textContent)&&typeof el==='function'&&qaBoot.ready.length>0"
                    ),
                    seconds=25,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js(
                    "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-offline-handoff-panel').closest('details').open=true"
                )
                if not muted:
                    until(lambda: js("!el('send').disabled"))

            def turn(text, expected=None):
                until(lambda: js("!el('send').disabled"))
                js(
                    f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")
                if expected:
                    until(
                        lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})"), seconds=15
                    )
                until(lambda: js("!el('send').disabled"), seconds=15)
                # Wait for the already queued ordinary display acknowledgement
                # and a subsequent state receipt instead of racing its journal.
                states = js("qaBoot.states")
                js("studioRefresh()")
                until(lambda: js(f"qaBoot.states>{states}"))

            def note_field(field, value):
                js(
                    f"{{const e=el('studio-offline-handoff-{field}');e.value={json.dumps(value)};e.dispatchEvent(new Event('input',{{bubbles:true}}));}}"
                )

            def inspect():
                js("el('studio-offline-handoff-panel').closest('details').open=true")
                until(
                    lambda: js(
                        "!el('studio-offline-handoff-panel').hidden&&!el('studio-offline-handoff-inspect').disabled"
                    )
                )
                prev = js("qaBoot.handoff.length")
                click("#studio-offline-handoff-inspect")
                until(lambda: js(f"qaBoot.handoff.length>{prev}"))
                return js("qaBoot.handoff.at(-1).status")

            def save_note(pair):
                assert inspect() == "listed"
                click("#studio-offline-handoff-new")
                note_field("subject", pair[0])
                note_field("text", pair[1])
                click("#studio-offline-handoff-save")
                until(
                    lambda: js(
                        "el('studio-offline-handoff-status').textContent==='Saved locally. Nothing is queued or sent.'"
                    )
                )

            def inspect_note(pair, other):
                assert inspect() == "listed"
                assert js("Array.from(el('studio-offline-handoff-list').options,x=>x.textContent)") == [
                    pair[0]
                ]
                click("#studio-offline-handoff-open")
                until(
                    lambda: js("el('studio-offline-handoff-status').textContent==='Opened exact local note.'")
                )
                assert js("el('studio-offline-handoff-text').value") == pair[1] and not js(
                    f"el('studio-offline-handoff-panel').textContent.includes({json.dumps(other[0])})"
                )

            def fresh_note_view():
                return js(
                    "el('studio-offline-handoff-body').hidden&&!el('studio-offline-handoff-text').value&&!el('studio-offline-handoff-subject').value"
                )

            def ended():
                return (
                    js(
                        "el('studio-header-state').textContent==='Session ended'&&el('thread').textContent===''&&!el('text').value&&el('home-drafts').hidden&&!el('home-body').value&&el('studio-offline-handoff-panel').hidden"
                    )
                    and fresh_note_view()
                )

            def leave():
                click("#leave")
                until(ended, seconds=12)

            def list_checklist():
                js(
                    "{const details=el('studio-local-checklist').closest('details');if(details)details.open=true;true}"
                )
                until(
                    lambda: js(
                        "!el('studio-local-checklist').hidden&&!el('studio-local-checklist-open').disabled"
                    )
                )
                prev = js("qaBoot.checklist.length")
                click("#studio-local-checklist-open")
                until(lambda: js(f"qaBoot.checklist.length>{prev}&&qaBoot.checklist.at(-1)?.view"))
                return js("qaBoot.checklist.at(-1).view")

            def create_checklist():
                assert list_checklist()["items"] == []
                click("#studio-local-checklist-new")
                js(
                    f"el('studio-local-checklist-title').value={json.dumps(CHECKLIST)};el('studio-local-checklist-title').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#studio-local-checklist-preview")
                until(
                    lambda: js(
                        "!!el('studio-local-checklist-confirm')&&!el('studio-local-checklist-confirm').disabled"
                    )
                )
                click("#studio-local-checklist-confirm")
                until(lambda: js("qaBoot.checklist.at(-1)?.result?.status==='created'"))
                assert checklist() == [(CHECKLIST, None, "open")]

            def open_home():
                js("el('home-drafts').open=true")
                until(lambda: js("homeRequest===null&&!el('home-drafts').hidden"))

            with runtime(directory, "owner", 0, "owner-before-crash", exits) as (url, stop):
                connect(url)
                assert js("qaBoot.ready.at(-1).offline&&!qaBoot.ready.at(-1).crew")
                create_checklist()
                turn("Company on personal", "Company is on in personal")
                save_note(PERSONAL)
                turn("Company on habitat", "Company is on in habitat")
                save_note(HABITAT)
                assert notes() == [("habitat", *HABITAT), ("personal", *PERSONAL)] and not crew_notes()
                note_field("text", UNSAVED)
                assert js("el('studio-offline-handoff-text').value") == UNSAVED
                before = active_session("owner")
                assert len(before) == 1
                if require_immediate:
                    with runtime(directory, "normal", 0, "normal-contender-denied", exits) as (
                        contender_url,
                        stop_contender,
                    ):
                        parts = urlsplit(contender_url)
                        origin = f"http://{parts.netloc}"
                        try:
                            with socket_connect(
                                f"ws://{parts.netloc}/session", origin=origin, proxy=None
                            ) as wire:
                                wire.send(
                                    json.dumps({"token": parts.fragment, "studio_protocol": STUDIO_PROTOCOL})
                                )
                                wire.recv(timeout=5)
                            raise AssertionError("concurrent normal owner unexpectedly accepted")
                        except ConnectionClosed as closed:
                            assert (
                                closed.rcvd is not None
                                and closed.rcvd.code == 1013
                                and closed.rcvd.reason == "Owner Studio occupied"
                            )
                        assert (
                            active_session("owner") == before
                            and js("el('studio-offline-handoff-text').value") == UNSAVED
                        )
                        stop_contender(False)
                    mark("actual-concurrent-normal-owner-denied-without-fencing-offline-session")
                screenshot("owner-before-abrupt-exit")
                started = time.monotonic()
                stop()
                until(ended, seconds=12)
                blackout = round(1000 * (time.monotonic() - started), 2)
                assert not any(UNSAVED in r[2] for r in notes())
                integrity()
                no_external()
                old = active_session("owner")
                mark(
                    "owner-actual-abrupt-process-exit-current-ui-cleared",
                    owner_socket_retire_ms=blackout,
                    orphan_rows_after_crash=len(old),
                )

            with runtime(directory, "owner", 0, "owner-immediate-restart", exits) as (url, stop):
                connect(url)
                assert fresh_note_view()
                status = inspect()
                if require_immediate:
                    assert status == "listed" and dict(active_session("owner"))[before[0][0]] == 0
                if status == "listed":
                    assert js("Array.from(el('studio-offline-handoff-list').options,x=>x.textContent)") == [
                        HABITAT[0]
                    ]
                    click("#studio-offline-handoff-open")
                    until(
                        lambda: js(
                            "el('studio-offline-handoff-status').textContent==='Opened exact local note.'"
                        )
                    )
                    assert js("el('studio-offline-handoff-text').value") == HABITAT[1]
                else:
                    assert status == "unavailable" and fresh_note_view()
                    assert before[0] in active_session("owner") and before[0][1] > time.time()
                mark(
                    "immediate-restart-measured-existing-session-fence",
                    immediate_handoff_status=status,
                    old_session_remaining_seconds=max(0, round(before[0][1] - time.time(), 2)),
                )
                if require_immediate:
                    assert js("el('studio-prior-session-wait').hidden")
                    mark("exact-held-role-immediate-owner-recovery-no-wait")
                leave()
                stop(False)
                no_external()

            with runtime(directory, "owner", LIFETIME + 60, "owner-delayed-restart", exits) as (url, stop):
                connect(url)
                assert fresh_note_view()
                inspect_note(HABITAT, PERSONAL)
                turn("Company on personal", "Company is on in personal")
                inspect_note(PERSONAL, HABITAT)
                turn("Company off")
                view = list_checklist()
                assert len(view["items"]) == 1 and view["items"][0]["title"] == CHECKLIST
                assert time.time() + LIFETIME + 60 > baseline["due"] and checklist() == [
                    (CHECKLIST, None, "open")
                ]
                screenshot("owner-delayed-reboot-verified-checklist")
                leave()
                stop(False)
                no_external()
                integrity()
                mark("delayed-restart-exact-habitat-personal-checklist-no-external-replay")

            if require_immediate:
                # Deliberately synthetic unmarked legacy row; no authority to
                # retire it just because this fixture knows there is no process.
                legacy = "f" * 32
                legacy_expiry = time.time() + LIFETIME + 120
                with store.db() as db:
                    db.execute(
                        "INSERT INTO local_voice_sessions VALUES(?,?,?,?)",
                        (legacy, "owner", store.account("owner")["epoch"], legacy_expiry),
                    )
                with runtime(directory, "normal", 0, "normal-legacy-wait", exits) as (url, stop):
                    connect(url)
                    assert not js("qaBoot.ready.at(-1).offline")
                    until(lambda: js("!el('studio-prior-session-wait').hidden"))
                    turn("Company on personal")
                    assert inspect() == "unavailable" and fresh_note_view()
                    assert dict(active_session("owner"))[legacy] == legacy_expiry
                    screenshot("legacy-owner-session-wait")
                    leave()
                    stop(False)
                    no_external()
                    mark("actual-normal-legacy-wait-explicit-no-unsafe-retirement")

            with runtime(crew_directory, "crew", LIFETIME + 60, "crew-before-crash", exits) as (url, stop):
                connect(url)
                assert js("qaBoot.ready.at(-1).crew&&!qaBoot.ready.at(-1).offline")
                turn("Company on drycrew", "Context: drycrew.")
                assert js("el('studio-offline-handoff-panel').hidden")
                open_home()
                assert (
                    len(notes()) == 2
                    and not crew_read("SELECT * FROM studio_offline_handoff")
                    and not crew_read("SELECT * FROM studio_local_checklist")
                )
                for k, v in CREW.items():
                    js(f"el('home-{k}').value={json.dumps(v)}")
                click("#home-save")
                until(lambda: len(crew_notes()) == 1)
                assert json.loads(crew_notes()[0][0]) == CREW and crew_notes()[0][1:] == (
                    "queued-local",
                    None,
                )
                publish_request(request_path(crew_store.path))
                signal = read_request(request_path(crew_store.path))
                until(
                    lambda: js("companyMuted&&el('home-drafts').hidden&&!el('home-body').value"), seconds=10
                )
                until(
                    lambda: (
                        crew_read("SELECT muted FROM company_state WHERE account_id=?", (CREW_ACCOUNT,))
                        == [(1,)]
                    )
                )
                until(
                    lambda: (
                        crew_read(
                            "SELECT request_id FROM crew_priority_signals WHERE account_id=?", (CREW_ACCOUNT,)
                        )
                        == [(signal,)]
                    )
                )
                stop()
                until(ended)
                integrity()
                no_external()
                mark("crew-operator-mute-durable-before-abrupt-exit")

            publish_request(request_path(crew_store.path))
            next_signal = read_request(request_path(crew_store.path))
            assert next_signal != signal
            with runtime(crew_directory, "crew", 2 * (LIFETIME + 60), "crew-restart-muted", exits) as (
                url,
                stop,
            ):
                connect(url, muted=True)
                until(lambda: js("companyMuted&&el('mic').disabled&&el('home-drafts').hidden"))
                until(
                    lambda: (
                        crew_read(
                            "SELECT request_id FROM crew_priority_signals WHERE account_id=?", (CREW_ACCOUNT,)
                        )
                        == [(next_signal,)]
                    )
                )
                assert js("el('studio-offline-handoff-panel').hidden&&!el('home-body').value")
                assert crew_read("SELECT muted FROM company_state WHERE account_id=?", (CREW_ACCOUNT,)) == [
                    (1,)
                ]
                screenshot("crew-muted-after-restart")
                turn("Resume company")
                until(lambda: js("!companyMuted&&!browserMute"))
                assert crew_read("SELECT muted FROM company_state WHERE account_id=?", (CREW_ACCOUNT,)) == [
                    (0,)
                ]
                assert js("el('studio-offline-handoff-panel').hidden")
                open_home()
                until(lambda: js("!el('home-open').disabled"))
                click("#home-open")
                until(lambda: js("el('home-body').value.length>0"))
                assert js("[el('home-to').value,el('home-subject').value,el('home-body').value]") == list(
                    CREW.values()
                )
                assert notes() == [("habitat", *HABITAT), ("personal", *PERSONAL)]
                assert not read("SELECT * FROM home_drafts") and not crew_read(
                    "SELECT * FROM studio_offline_handoff"
                )
                assert json.loads(crew_notes()[0][0]) == CREW and crew_notes()[0][1:] == (
                    "queued-local",
                    None,
                )
                screenshot("crew-private-draft-after-manual-resume")
                leave()
                stop(False)
                integrity()
                no_external()
                mark("crew-new-offline-operator-signal-reboot-mute-manual-resume-private-draft")
        marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert (
            len(marker) == 1
            and marker[0]["verified_closed"] is True
            and marker[0]["body_state"] == "completed"
        )
        assert all(
            sha256(p.read_bytes()).hexdigest() == source_hashes[str(p.relative_to(ROOT))] for p in sources
        )
        mark(
            "closed",
            complete=True,
            provider_calls=0,
            model_calls=0,
            independent_external_task_unchanged=True,
            sqlite_integrity=True,
            browser_closed=True,
            source_pin_unchanged=True,
        )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--child", type=Path)
    p.add_argument("--mode", choices=("owner", "normal", "crew"))
    p.add_argument("--offset", type=float, default=0)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--chrome", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--expect-immediate", action="store_true")
    a = p.parse_args()
    if a.child is not None:
        child(a.child, a.mode, a.offset, a.manifest)
    else:
        print(json.dumps(run(a.chrome, a.output, a.expect_immediate), indent=2))

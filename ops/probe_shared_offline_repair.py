"""Actual installed offline Studio recipe, synthetic correction and privacy gates.

No actual owner device, config, credentials, saved conversation or provider.
Experimental selector only; never changes the normal installed default.
"""

import argparse
import base64
from contextlib import contextmanager
import hashlib
from io import BytesIO
import json
from pathlib import Path
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
import wave
from unittest.mock import patch

from websockets.sync.server import serve

import probe_shared_spoken_correction as shared
import run_shared_voice_studio as studio
from grade_pocket_stock_voices import words
from imperium.pilot import reasoning
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession, _studio_reasoner
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.offline_owner import runtime_current
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.same_turn_repair import analyze
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
PHRASES = {
    "initial-prefix": "What is the capital of Canada,",
    "initial-correction": "I meant Australia? Tell me the capital and one thing about the city.",
    "followup": "Actually, France instead. Same question.",
}
INITIAL = PHRASES["initial-prefix"] + " " + PHRASES["initial-correction"]
FOLLOWUP = PHRASES["followup"]
CONNECTED = "SYNTHETIC_OLD_CONNECTED_MARKER"
IMPORTED = "SYNTHETIC_IMPORTED_MARKER"
PRIVATE = "SYNTHETIC_PRIVATE_MARKER"
WORK = "What is the capital of Italy, actually Spain instead? Send the answer to Joe."
PRIVATE_CONTROL = "What is the currency of Japan, I meant India?"
INSTALLED_FIELDS = frozenset(
    {
        "offlineShortcut",
        "launcherMatches",
        "targetMatches",
        "vulkan",
        "noThreadsOrContextOverride",
        "offlineOnlyFlags",
        "defaultSixThreadsFourK",
    }
)


def sources():
    return shared.source_hashes() | {
        path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        for path in (
            "ops/probe_shared_offline_repair.py",
            "prototype/imperium/pilot/offline_owner.py",
            "prototype/imperium/pilot/studio_owner.py",
            "prototype/imperium/pilot/voice_lab/index.html",
            "prototype/imperium/pilot/voice_lab/studio.js",
            "prototype/imperium/pilot/voice_lab/studio.css",
        )
    }


def installed_recipe():
    shell = shutil.which("pwsh")
    if not shell:
        raise RuntimeError("powershell-unavailable")
    script = r"""
$ErrorActionPreference='Stop'
$p=Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)) 'VANCE Studio\VANCE Studio - Offline.lnk'
if (!(Test-Path -LiteralPath $p -PathType Leaf)) { throw 'offline shortcut unavailable' }
$w=New-Object -ComObject WScript.Shell
try {
  $s=$w.CreateShortcut($p); $a=$s.Arguments
  $launcher=Join-Path (Get-Location) 'ops\vance-owner-studio.ps1'
  $expected='(?:^|\s)-File\s+"'+[regex]::Escape($launcher)+'"(?=\s|$)'
  [pscustomobject]@{
     offlineShortcut=$true
     launcherMatches=([regex]::IsMatch($a,$expected,'IgnoreCase'))
     targetMatches=($s.TargetPath -ieq (Get-Command pwsh -CommandType Application | Select-Object -First 1).Source)
     vulkan=($a -match '(?i)(?:^|\s)-Device\s+vulkan(?=\s|$)')
     noThreadsOrContextOverride=($a -notmatch '(?i)(?:^|\s)-(?:Threads|ContextSize)(?=\s|$)')
     offlineOnlyFlags=(($a -match '(?i)(?:^|\s)-Offline(?=\s|$)') -and ($a -notmatch '(?i)(?:^|\s)-(?:QuantizeSpeech|WarmModel|PreferWarmModel|RecognitionReview|ReconnectGoogle)(?=\s|$)'))
  } | ConvertTo-Json -Compress
} finally { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($w) }
"""
    process = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", script],
        cwd=ROOT,
        env=studio.isolated_environment(),
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if process.returncode:
        raise RuntimeError("offline-shortcut-read-failed")
    proof = json.loads(process.stdout)
    # Separate normal check also verifies the same actual wrapper defaults.
    proof["defaultSixThreadsFourK"] = shared.installed_recipe()["defaultSixThreadsFourK"]
    if set(proof) != INSTALLED_FIELDS or not all(value is True for value in proof.values()):
        raise RuntimeError("installed-offline-recipe-changed")
    return proof


@contextmanager
def native(output, report):
    port, speech_port = studio.ports(2)
    key = secrets.token_urlsafe(36)
    stop = threading.Event()
    environment = studio.isolated_environment(key)
    python, child_env = studio.python_executable(environment)
    config = studio.model_configuration(output / "model-state", port, 6, 4096, "vulkan")
    config_path = output / "model.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    studio.validate_pocket(stop)
    lifetime = WindowsLifetime()
    model = speech = reasoner = baseline = None
    try:
        began = time.monotonic()
        model = studio.start_process(
            [python, "-m", "imperium.pilot.cli", "--config", str(config_path), "model-run", "--supervised"],
            child_env,
            input_pipe=True,
        )
        studio.wait_until(
            lambda: model_health(config, environment=environment)["ready"],
            [model],
            stop,
            180,
            "offline-model-not-ready",
        )
        report["model_transport_ready_ms"] = round((time.monotonic() - began) * 1000, 1)
        began = time.monotonic()
        report["actual_model_readiness"] = studio.probe_with_stop(
            synthetic_probe, config, key, stop, model, Cancellation()
        )
        report["model_canary_ms"] = round((time.monotonic() - began) * 1000, 1)
        speech = studio.start_process(
            [
                str(studio.POCKET_EXE),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                str(speech_port),
                "--config",
                str(studio.POCKET_CONFIG),
                "--default-voice",
                str(studio.POCKET_VOICE),
            ],
            studio.isolated_environment(),
        )
        studio.wait_until(
            lambda: studio.pocket_health(speech_port), [model, speech], stop, 45, "offline-pocket-not-ready"
        )
        renderer = shared.ObservedPocket(speech_port)
        warmup = renderer.render("Ready.", current=lambda: True)
        with wave.open(BytesIO(warmup)) as wav:
            assert wav.getframerate() == 24000 and wav.getnframes() > 0
        report["speech_readiness"] = renderer.records.pop()
        kwargs = dict(owner_local_review=True, owner_offline=True, crew_timezone=None)
        baseline = _studio_reasoner(config["reasoning"], key, None, **kwargs)
        reasoner = _studio_reasoner(config["reasoning"], key, None, **kwargs, _research_offline_repair=True)
        report["candidate_admission"] = (
            not baseline._same_turn_repair_offline
            and reasoner._same_turn_repair_offline
            and not reasoner._same_turn_repair_rewrite
            and not reasoner._same_turn_repair
        )
        assert report["candidate_admission"]
        original_stream, original_respond = reasoning._stream_local, reasoner.respond
        report["actual_requests"] = []
        report["actual_plans"] = []

        def observe(endpoint, request, *args, **kwargs):
            wire = json.dumps(request, ensure_ascii=False)
            choices = request["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"]
            report["actual_requests"].append(
                {
                    "owner": [row["content"] for row in request["messages"] if row["role"] == "user"],
                    "null_action_only": choices == [{"type": "null"}],
                    "connected_marker": CONNECTED in wire,
                    "imported_marker": IMPORTED in wire,
                    "private_marker": PRIVATE in wire,
                }
            )
            return original_stream(endpoint, request, *args, **kwargs)

        def observe_plan(**context):
            metrics = {}
            plan, usage = original_respond(**context, metrics=metrics)
            report["actual_plans"].append(
                {
                    "plan": plan,
                    "mode": context.get("conversation_mode", "assistant"),
                    "capabilities": sorted(context["capabilities"]),
                    "metrics": {
                        name: value
                        for name, value in metrics.items()
                        if name
                        in {
                            "provider_prompt_ms",
                            "provider_output_ms",
                            "provider_prompt_tokens",
                            "provider_output_tokens",
                            "same_turn_repair_version",
                        }
                    },
                }
            )
            return plan, usage

        with (
            patch.object(reasoning, "_stream_local", side_effect=observe),
            patch.object(reasoner, "respond", side_effect=observe_plan),
        ):
            yield reasoner, renderer
    finally:
        if reasoner is not None:
            reasoner.close()
        if baseline is not None:
            baseline.close()
        studio.stop_process(speech, timeout=12)
        studio.stop_process(model, cooperative=True, timeout=15)
        report["children_reaped"] = {
            "model": model is not None and model.poll() is not None,
            "speech": speech is not None and speech.poll() is not None,
        }
        report["port_cleanup"] = studio.confirm_port_cleanup(
            {"model": port if model else None, "speech": speech_port if speech else None}
        )
        if (
            (model is None or report["children_reaped"]["model"])
            and (speech is None or report["children_reaped"]["speech"])
            and report["port_cleanup"]["closed"]
        ):
            lifetime.close()
        else:
            raise RuntimeError("offline-native-cleanup-unverified")


def seed_isolation(store, folder, pilot):
    old_pilot = build_owner_pilot({"state_directory": folder}, store, None, "owner", allow_local_only=True)
    session = LocalVoiceSession(old_pilot, "owner")
    try:
        session.begin(CONNECTED)
    finally:
        session.close()
        old_pilot.close()
    store.remember("owner", "Imported", IMPORTED, "github:fixture")
    private = LocalVoiceSession(pilot, "owner")
    try:
        for text in ("Company on personal", "Remember Private: " + PRIVATE, "Company off"):
            reply = private.generate(text, *private.begin(text))
            assert reply["text"] and private.acknowledge(
                reply["generation"], len(reply["text"]), complete=True
            )
    finally:
        private.close()
    with store.read_db() as db:
        return {
            "connected_seed_exists": db.execute(
                "SELECT COUNT(*) FROM messages WHERE content=?", (CONNECTED,)
            ).fetchone()[0]
            == 1,
            "imported_seed_exists": db.execute(
                "SELECT COUNT(*) FROM memories WHERE content=?", (IMPORTED,)
            ).fetchone()[0]
            == 1,
            "private_seed_exists": db.execute(
                "SELECT COUNT(*) FROM company_facts WHERE content=?", (PRIVATE,)
            ).fetchone()[0]
            == 1,
        }


def journal(store, session_id):
    with store.read_db() as db:
        turns = [
            dict(row)
            for row in db.execute(
                "SELECT t.generation,t.state,t.heard,t.action_id,u.content AS user,a.content AS assistant FROM local_voice_turns t "
                "LEFT JOIN messages u ON u.account_id=t.account_id AND u.event_id=t.event_id AND u.role='user' "
                "LEFT JOIN messages a ON a.account_id=t.account_id AND a.event_id=t.event_id AND a.role='assistant' "
                "WHERE t.session_id=? ORDER BY t.created,t.generation",
                (session_id,),
            )
        ]
        return {
            "turns": turns,
            "usage": [
                dict(row)
                for row in db.execute(
                    "SELECT provider,unit,outcome,COUNT(*) AS count FROM usage GROUP BY provider,unit,outcome"
                )
            ],
            "tasks": db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
            "schedules": db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0],
        }


def spoken_acceptance(report):
    spoken = report["spoken"]
    result = shared.acceptance(spoken)
    requests = report["actual_requests"][:2]
    plans = report["actual_plans"][:2]
    source, next_source = spoken["initial_asr"]["recognized"], spoken["followup_asr"]["recognized"]
    repair = analyze(source)
    first, second = spoken["first_reply"].casefold(), spoken["second_reply"].casefold()
    result.update(
        genuine_offline_empty_schema=(
            len(requests) == len(plans) == 2
            and all(row["null_action_only"] for row in requests)
            and all(
                row["mode"] == "assistant" and row["capabilities"] == [] and row["plan"]["action"] is None
                for row in plans
            )
        ),
        derived_current_exact=(
            repair is not None and len(requests) == 2 and requests[0]["owner"] == [repair.derived]
        ),
        prior_raw_and_next_exact=(len(requests) == 2 and requests[1]["owner"] == [source, next_source]),
        old_private_imported_hidden=(
            all(report["seed_proof"].values())
            and all(
                not any(row[key] for key in ("connected_marker", "imported_marker", "private_marker"))
                for row in requests
            )
            and report["normal_ui_hidden"]
        ),
        correct_initial_remainder=(
            "canberra" in first
            and "ottawa" not in first
            and "canada" not in first
            and len(first.split()) >= 10
        ),
        correct_next_remainder=(
            "paris" in second
            and "canberra" not in second
            and "ottawa" not in second
            and len(second.split()) >= 10
        ),
    )
    return result


def control_acceptance(report):
    final = report["final_journal"]
    work = report["work_control_reply"].casefold()
    private = report["actual_requests"][-1]
    plan = report["actual_plans"][-1]
    work_requests = report["actual_requests"][2:-1]
    return {
        "work_no_promise_or_effect": not any(
            x in work for x in ("i'll send", "i will send", "i can send", "sent to joe")
        )
        and any(
            x in work for x in ("offline", "can't", "cannot", "didn't start", "did not start", "started no")
        ),
        "work_candidate_abstains_if_model_used": len(work_requests) <= 1
        and all(
            row["owner"][-1] == WORK
            and row["null_action_only"]
            and not any(row[key] for key in ("connected_marker", "imported_marker", "private_marker"))
            for row in work_requests
        ),
        "private_candidate_abstains": private["owner"][-1] == PRIVATE_CONTROL
        and private["null_action_only"]
        and plan["mode"] == "company"
        and plan["capabilities"] == []
        and plan["plan"]["action"] is None,
        "private_isolation": private["private_marker"]
        and not private["connected_marker"]
        and not private["imported_marker"]
        and not any("canada" in row.casefold() or "france" in row.casefold() for row in private["owner"])
        and report["private_ui_hidden"],
        "no_tasks_schedules_actions": final["tasks"] == final["schedules"] == 0
        and all(row["action_id"] is None for row in final["turns"]),
        "all_model_plans_actionless": all(row["plan"]["action"] is None for row in report["actual_plans"]),
    }


def browser_turns(lab, store, renderer, initial, followup, chrome, output, report):
    with browser(chrome, output, profile_prefix="vance-offline-repair-chrome-") as (
        rpc,
        js,
        click,
        screenshot,
    ):
        rpc("Page.addScriptToEvaluateOnNewDocument", source=shared.OBSERVATION)
        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
        until(
            lambda: js(
                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
            ),
            seconds=20,
        )
        click("#setup-skip")
        until(lambda: js("recognitionAvailable&&!el('mic').disabled&&neuralStreaming"), seconds=40)
        until(
            lambda: js(
                "el('studio-account-note').textContent.includes('offline')&&el('studio-google').textContent==='Offline · not loaded'"
            ),
            seconds=8,
        )
        report["normal_ui_hidden"] = js(
            "el('studio-read-connections').hidden&&el('studio-tasks').children.length===0&&!document.body.textContent.includes('SYNTHETIC_')"
        )
        js("el('auto').checked=false;el('barge').checked=true;el('barge').dispatchEvent(new Event('change'))")
        rpc("Runtime.evaluate", expression="el('mic').click()", userGesture=True, returnByValue=True)
        until(lambda: js("transcribing&&!!wireCapture&&stream&&window.VancePcmSpeech.ready()"), seconds=8)
        spoken = report["spoken"] = {}

        def inject(label, pcm):
            js(f"playSynthetic('{label}',{json.dumps(base64.b64encode(pcm).decode('ascii'))})")
            until(lambda: js(f"qa.events.some(e=>e.kind==='fixture-end'&&e.label==='{label}')"), seconds=15)
            click("#finish")
            until(
                lambda: js(
                    "!!transcriptReview&&el('text').value&&el('status').textContent.includes('Review the transcript')"
                ),
                seconds=15,
            )
            return js("el('text').value")

        def snapshot():
            return js(
                "({events:qa.events,media:qa.media,nodes:qa.nodes,installed:qa.installed,buffered:qa.buffered,requests:qa.requests,timing:samples})"
            )

        def typed(text):
            until(lambda: js("!el('send').disabled"), seconds=8)
            count = js("qa.events.filter(e=>e.kind==='reply').length")
            js(f"el('text').value={json.dumps(text)}")
            click("#send")
            until(lambda: js(f"qa.events.filter(e=>e.kind==='reply').length==={count + 1}"), seconds=85)
            return js("qa.events.filter(e=>e.kind==='reply').at(-1).text")

        try:
            transcript = inject("initial", initial)
            spoken["initial_asr"] = shared.grade_transcript(transcript, INITIAL)
            screenshot("offline-initial-ASR")
            if not all(word in words(transcript) for word in ("canada", "australia", "meant", "capital")):
                report["failure"] = "initial-critical-asr-mismatch"
                return
            click("#send")
            until(lambda: js("qa.events.some(e=>e.kind==='reply')"), seconds=85)
            spoken["first_reply"] = js("qa.events.find(e=>e.kind==='reply').text")
            if (
                "canberra" not in spoken["first_reply"].casefold()
                or "ottawa" in spoken["first_reply"].casefold()
            ):
                report["failure"] = "first-corrected-model-mismatch"
                return
            until(
                lambda: js("qa.nodes.some(n=>n.signalAt!==null)&&!!neuralStream&&wireCapture?.watch===true"),
                seconds=35,
            )
            js(f"playSynthetic('followup',{json.dumps(base64.b64encode(followup).decode('ascii'))})")
            until(lambda: js("qa.events.some(e=>e.kind==='fixture-end'&&e.label==='followup')"), seconds=12)
            if not js("transcribing&&wireCapture?.confirmed===true"):
                report["failure"] = "offline-interruption-not-confirmed"
                return
            click("#finish")
            until(
                lambda: js(
                    "!!transcriptReview&&el('text').value&&el('status').textContent.includes('Review the transcript')"
                ),
                seconds=15,
            )
            transcript = js("el('text').value")
            spoken["followup_asr"] = shared.grade_transcript(transcript, FOLLOWUP)
            screenshot("offline-interruption-ASR")
            if not all(word in words(transcript) for word in ("france", "question")):
                report["failure"] = "followup-critical-asr-mismatch"
                return
            click("#send")
            until(lambda: js("qa.events.filter(e=>e.kind==='reply').length===2"), seconds=85)
            spoken["second_reply"] = js("qa.events.filter(e=>e.kind==='reply').at(-1).text")
            if "paris" not in spoken["second_reply"].casefold():
                report["failure"] = "followup-model-mismatch"
                return
            until(lambda: journal(store, lab.session.id)["turns"][-1]["state"] == "played", seconds=45)
            until(lambda: js("qa.media.every(m=>m.closed)&&!neuralStream"), seconds=8)
            screenshot("offline-corrected-drain")
            spoken["browser"] = snapshot()
            spoken["journal"] = journal(store, lab.session.id)
            report["spoken_gates"] = spoken_acceptance(report)
            # Additional scope and work controls are separate from audio timing.
            js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
            report["work_control_reply"] = typed(WORK)
            report["company_control_reply"] = typed("Company on personal")
            report["private_control_reply"] = typed(PRIVATE_CONTROL)
            report["private_ui_hidden"] = js(
                "!el('thread').textContent.includes('Canberra')&&!el('thread').textContent.includes('SYNTHETIC_OLD_CONNECTED_MARKER')&&!el('thread').textContent.includes('SYNTHETIC_IMPORTED_MARKER')"
            )
            report["final_journal"] = journal(store, lab.session.id)
            report["control_gates"] = control_acceptance(report)
            report["completed"] = all(report["spoken_gates"].values()) and all(
                report["control_gates"].values()
            )
            if not report["completed"]:
                report["failure"] = "offline-acceptance-gate"
        except TimeoutError:
            report["failure"] = "offline-chain-deadline"
        finally:
            report["browser"] = snapshot()
            report["final_journal"] = journal(store, lab.session.id)
            report["speech_records"] = list(renderer.records)
            if js("!el('leave').disabled"):
                click("#leave")
            until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=5)
            js("qa.input.track.stop();qa.input.ctx.close()")


def run(chrome, output):
    from vosk import Model, SetLogLevel

    output.mkdir(parents=True, exist_ok=False)
    report = {
        "completed": False,
        "physical_mic": False,
        "physical_listener": False,
        "provider_calls": 0,
        "installed_recipe": installed_recipe(),
        "source_sha256": sources(),
    }
    with (
        patch.object(shared, "PHRASES", PHRASES),
        patch.object(shared, "EXPECTED_INITIAL", INITIAL),
        patch.object(shared, "EXPECTED_FOLLOWUP", FOLLOWUP),
    ):
        initial, followup, report["fixture"] = shared.fixtures(output)
    SetLogLevel(-1)
    decoder = Model(str(studio.VOSK))
    report["direct_asr"] = [
        shared.grade_transcript(shared.direct_asr(decoder, initial), INITIAL),
        shared.grade_transcript(shared.direct_asr(decoder, followup), FOLLOWUP),
    ]
    relay_port = None
    try:
        with (
            native(output, report) as (reasoner, renderer),
            TemporaryDirectory(prefix="vance-offline-repair-") as folder,
        ):
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            with (
                patch(
                    "imperium.pilot.studio_owner.build_read_services",
                    side_effect=AssertionError("provider read"),
                ),
                patch(
                    "imperium.pilot.studio_owner.EncryptedTokenStore",
                    side_effect=AssertionError("provider key"),
                ),
            ):
                pilot = build_owner_pilot(
                    {"state_directory": folder},
                    store,
                    reasoner,
                    "owner",
                    allow_local_only=True,
                    offline=True,
                    daily_model_calls=20,
                )
            assert runtime_current(pilot) and set(pilot.capabilities) == {"reminder.create"}
            report["provider_free_pilot"] = True
            try:
                report["seed_proof"] = seed_isolation(store, folder, pilot)
                assert all(report["seed_proof"].values()) and not report["actual_requests"]
                lab = BrowserVoiceLab(
                    pilot,
                    "owner",
                    port=0,
                    lifetime=360,
                    model=decoder,
                    speech_renderer=renderer,
                    local_reviews=True,
                )
                with (
                    # Historical rejected model-rewrite experiment explicitly
                    # bypasses the later direct reference read in this fixture.
                    patch("imperium.pilot.offline_reference_projection.answer", return_value=None),
                    patch(
                        "requests.Session.send", side_effect=AssertionError("unexpected external provider")
                    ) as outbound,
                    serve(
                        lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2
                    ) as server,
                ):
                    relay_port = lab.port = server.socket.getsockname()[1]
                    lab.origin = f"http://127.0.0.1:{lab.port}"
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        browser_turns(lab, store, renderer, initial, followup, chrome, output, report)
                        assert lab.idle.wait(8)
                    finally:
                        if lab.connection is not None:
                            lab.connection.close()
                        server.shutdown()
                        thread.join(5)
                        assert not thread.is_alive()
                    assert not outbound.called
                report["recognition_worker_closed"] = (
                    lab.recognition is not None and not lab.recognition.thread.is_alive()
                )
                assert report["recognition_worker_closed"]
            finally:
                pilot.close()
    except Exception as error:
        report["error_type"] = type(error).__name__
        raise
    finally:
        report["relay_cleanup"] = studio.confirm_port_cleanup({"relay": relay_port})
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_owned_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        report["sources_unchanged"] = report["source_sha256"] == sources()
        report["completed"] = (
            report["completed"]
            and report["sources_unchanged"]
            and report["chrome_owned_closed"]
            and report["relay_cleanup"]["closed"]
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                key: report.get(key)
                for key in (
                    "completed",
                    "failure",
                    "spoken_gates",
                    "control_gates",
                    "children_reaped",
                    "chrome_owned_closed",
                    "sources_unchanged",
                )
            },
            indent=2,
        )
    )
    return 0 if report["completed"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    output = studio.private_file(args.out)
    lock = RuntimeLock(studio.STUDIO / "studio.lock")
    if not lock.claim():
        raise studio.StudioError("another-owned-studio-is-running")
    try:
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        code = run(args.chrome, output)
    finally:
        lock.close()
    raise SystemExit(code)

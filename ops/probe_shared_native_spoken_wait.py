"""Actual pinned offline Studio recognized voice, honest wait, Qwen and Pocket.

Two public synthetic mic questions, real Vosk and real selected stock
speech, disposable account and muted Chrome. No actual owner device,
credentials, private data, provider, spending, or substituted model.
"""

import argparse
import audioop
import base64
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch
import wave

from websockets.sync.server import serve

import run_shared_voice_studio as studio
import probe_shared_offline_repair as offline
from grade_pocket_stock_voices import words
from imperium.pilot import reasoning
from imperium.pilot.local_voice import BrowserVoiceLab, _studio_reasoner
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices, STOCK_VOICES
from imperium.pilot.profiles import validate_communication
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.reply_wait import ReplyWait, TEXT, valid_wav
from imperium.pilot.store import Store, encode
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from probe_shared_spoken_correction import direct_asr
from probe_spoken_wait_stock import TimedRenderer
from test_voice_studio_spoken_wait import WAIT_OBSERVATION
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


QUESTIONS = ("Why is the sky blue?", "What is a neutron star?")
ROOT = Path(__file__).resolve().parents[1]
VOICE = "pocket-alba"


def source_hashes():
    paths = (
        "ops/probe_shared_native_spoken_wait.py",
        "ops/probe_spoken_wait_stock.py",
        "ops/test_voice_studio_spoken_wait.py",
        "prototype/imperium/pilot/reply_wait.py",
        "prototype/imperium/pilot/voice_lab/speech-stream.js",
        "prototype/imperium/pilot/voice_lab/speech-worklet.js",
        "prototype/imperium/pilot/voice_lab/capture.js",
    )
    return offline.sources() | {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


class ObservedRenderer(TimedRenderer):
    def __init__(self, port, bank):
        super().__init__(port, bank)
        self.records = []

    def render(self, text, *, current):
        began = time.monotonic()
        row = {"kind": "wav", "text": text, "voice": self.stock_voice, "started": began}
        self.records.append(row)
        try:
            clip = super().render(text, current=current)
            row.update(size=len(clip), sha256=sha256(clip).hexdigest(), complete=True)
            if text == TEXT:
                row["valid_wait_wav"] = valid_wav(clip)
            return clip
        finally:
            row["ended"] = time.monotonic()

    def stream(self, text, *, current, _preview_voice=None):
        row = {
            "kind": "stream",
            "text": text,
            "voice": self.stock_voice,
            "started": time.monotonic(),
            "samples": 0,
        }
        self.records.append(row)
        try:
            for pcm in super().stream(text, current=current, _preview_voice=_preview_voice):
                row["samples"] += len(pcm) // 2
                yield pcm
            row["complete"] = True
        finally:
            row["ended"] = time.monotonic()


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
    assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE, current=lambda: not stop.is_set())
    assert set(assets) == set(STOCK_VOICES)
    lifetime = WindowsLifetime()
    model = speech = reasoner = None
    bank_port = None
    try:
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
            "model-not-ready",
        )
        report["readiness_canary"] = studio.probe_with_stop(
            synthetic_probe, config, key, stop, model, Cancellation()
        )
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
            lambda: studio.pocket_health(speech_port), [model, speech], stop, 45, "pocket-not-ready"
        )
        reasoner = _studio_reasoner(
            config["reasoning"], key, None, owner_local_review=True, owner_offline=True, crew_timezone=None
        )
        report["default_offline_factory"] = not (
            reasoner._same_turn_repair_offline
            or reasoner._same_turn_repair_rewrite
            or reasoner._offline_geography
        )
        assert report["default_offline_factory"]
        with StockVoiceBank(assets) as bank:
            bank_port = bank._server.server_port
            renderer = ObservedRenderer(speech_port, bank)
            yield reasoner, renderer
            report["bank_counts"] = bank.served_counts()
    finally:
        if reasoner is not None:
            reasoner.close()
        studio.stop_process(speech, timeout=12)
        studio.stop_process(model, cooperative=True, timeout=15)
        report["children_reaped"] = {
            "model": model is not None and model.poll() is not None,
            "speech": speech is not None and speech.poll() is not None,
        }
        report["port_cleanup"] = studio.confirm_port_cleanup(
            {
                "model": port if model else None,
                "speech": speech_port if speech else None,
                "stock_bank": bank_port,
            }
        )
        if (
            (model is None or report["children_reaped"]["model"])
            and (speech is None or report["children_reaped"]["speech"])
            and report["port_cleanup"]["closed"]
        ):
            lifetime.close()
        else:
            raise RuntimeError("owned-native-cleanup-unverified")


def synthetic_questions(renderer, vosk_model, report):
    fixtures = []
    renderer.select_stock_voice("pocket-george")
    for question in QUESTIONS:
        clip = renderer.render(question, current=lambda: True)
        with wave.open(BytesIO(clip), "rb") as source:
            assert (source.getframerate(), source.getnchannels(), source.getsampwidth()) == (24000, 1, 2)
            pcm = source.readframes(source.getnframes())
        pcm16 = audioop.ratecv(pcm, 2, 1, 24000, 16000, None)[0] + bytes(8000)
        recognized = direct_asr(vosk_model, pcm16)
        fixtures.append(pcm16)
        report["input_fixtures"].append(
            {
                "expected": question,
                "recognized": recognized,
                "exact": words(recognized) == words(question),
                "pcm_sha256": sha256(pcm16).hexdigest(),
                "samples": len(pcm16) // 2,
            }
        )
    assert all(row["exact"] for row in report["input_fixtures"]), "input-fixture-asr-mismatch"
    renderer.records.clear()
    return fixtures


@contextmanager
def observe_model(reasoner, report):
    original_stream, original_respond = reasoning._stream_local, reasoner.respond
    original_start, original_offer = ReplyWait.start, ReplyWait.offer
    report.update(model_calls=[], requests=[], markers=[], offers=[])

    def transport(endpoint, request, *args, **kwargs):
        choices = request["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"]
        report["requests"].append(
            {
                "users": [row["content"] for row in request["messages"] if row["role"] == "user"],
                "null_action_only": choices == [{"type": "null"}],
            }
        )
        return original_stream(endpoint, request, *args, **kwargs)

    def respond(**context):
        row = {"started": time.monotonic(), "empty_schema": not context["capabilities"]}
        report["model_calls"].append(row)
        metrics = {}
        try:
            plan, usage = original_respond(**context, metrics=metrics)
            row["no_action"] = plan["action"] is None
            row["plan_reply"] = plan["reply"]
            return plan, usage
        except Exception as error:
            row["retirement"] = type(error).__name__
            raise
        finally:
            row["ended"] = time.monotonic()
            row["metrics"] = {
                key: value
                for key, value in metrics.items()
                if key
                in {
                    "provider_prompt_ms",
                    "provider_output_ms",
                    "provider_cached_tokens",
                    "provider_output_tokens",
                }
            }

    def start(self, generation, request, scope, now):
        accepted = original_start(self, generation, request, scope, now)
        if accepted:
            report["markers"].append(
                {"generation": generation, "request": request, "scope": scope, "at": now}
            )
        return accepted

    def offer(self, generation, request, scope, now, **kwargs):
        accepted = original_offer(self, generation, request, scope, now, **kwargs)
        if accepted:
            report["offers"].append({"generation": generation, "request": request, "scope": scope, "at": now})
        return accepted

    with (
        patch.object(reasoning, "_stream_local", side_effect=transport),
        patch.object(reasoner, "respond", side_effect=respond),
        patch.object(ReplyWait, "start", start),
        patch.object(ReplyWait, "offer", offer),
    ):
        yield


def browser_turns(lab, store, renderer, fixtures, chrome, output, report):
    with browser(chrome, output, profile_prefix="vance-native-spoken-wait-chrome-") as (
        rpc,
        js,
        click,
        screenshot,
    ):
        rpc("Page.addScriptToEvaluateOnNewDocument", source=WAIT_OBSERVATION)
        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
        until(
            lambda: js(
                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
            ),
            seconds=30,
        )
        click("#setup-skip")
        until(lambda: js("recognitionAvailable&&!el('mic').disabled&&neuralStreaming"), seconds=40)
        assert js("stockVoiceState.active==='pocket-alba'&&!el('speak-wait').checked&&el('speak').checked")
        click("#speak-wait")
        until(lambda: js("el('wait-speech-status').textContent.includes('Ready')"), seconds=20)
        assert not report["model_calls"]
        report["gates"]["actual_selected_idle_preparation"] = True

        def spoken(index):
            js(
                "el('auto').checked=false;el('barge').checked=false;el('barge').dispatchEvent(new Event('change'))"
            )
            rpc("Runtime.evaluate", expression="el('mic').click()", userGesture=True, returnByValue=True)
            until(lambda: js("!!(transcribing&&wireCapture&&stream)"), seconds=10)
            label = f"question-{index}"
            js(
                f"playSynthetic({json.dumps(label)},{json.dumps(base64.b64encode(fixtures[index]).decode('ascii'))})"
            )
            until(
                lambda: js(f"qa.events.some(e=>e.kind==='fixture-end'&&e.label==={json.dumps(label)})"),
                seconds=15,
            )
            click("#finish")
            until(
                lambda: js("!!transcriptReview&&el('status').textContent.includes('Review the transcript')"),
                seconds=15,
            )
            actual = js("el('text').value")
            report["reviewed_asr"].append({"expected": QUESTIONS[index], "recognized": actual})
            assert words(actual) == words(QUESTIONS[index]), "actual-shared-asr-mismatch"
            assert js("!stream&&!micStarting&&!wireCapture")
            click("#send")  # unchanged actual recognition, not oracle substitution

        try:
            spoken(0)
            until(lambda: js("qa.waitAudio.length===1&&qa.waitAudio[0].signalAt!==null"), seconds=30)
            assert js("pending&&!el('thread').textContent.includes(" + json.dumps(TEXT) + ")")
            screenshot("native-wait-first-signal")
            until(lambda: js("qa.waitFrames.filter(row=>row.type==='reply').length===1"), seconds=75)
            until(
                lambda: offline.journal(store, lab.session.id)["turns"][-1]["state"] == "played", seconds=45
            )
            until(lambda: js("!pending&&!neuralStream&&qa.media.every(m=>m.closed)"), seconds=10)
            report["gates"]["first_native_wait_and_primary_drain"] = True
            spoken(1)
            until(lambda: js("qa.waitAudio.length===2&&qa.waitAudio[1].signalAt!==null"), seconds=30)
            assert js("pending")
            click("#stop")
            until(
                lambda: js("qa.waitAudio[1].pausedAt!==null&&el('status').textContent.includes('Paused')"),
                seconds=5,
            )
            until(
                lambda: (
                    len(report["model_calls"]) == 2
                    and "ended" in report["model_calls"][-1]
                    and not lab.session.busy
                ),
                seconds=75,
            )
            assert js("qa.waitFrames.filter(row=>row.type==='reply').length===1&&!pending")
            screenshot("native-wait-stop")
            report["gates"]["second_native_wait_stop_no_late_reply"] = True
        finally:
            report["browser"] = js(
                "({events:qa.events,audio:qa.waitAudio,frames:qa.waitFrames,stops:qa.waitStops,media:qa.media,nodes:qa.nodes,installed:qa.installed,buffered:qa.buffered,timing:samples})"
            )
            report["journal"] = offline.journal(store, lab.session.id)
            report["renderer_records"] = list(renderer.records)
            if not js("el('leave').disabled"):
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=5)
            js(
                "qa.syntheticInputs.forEach(input=>{input.track.stop();if(input.ctx.state!=='closed')input.ctx.close();})"
            )


def acceptance(report):
    gates = report["gates"]
    turns = report["journal"]["turns"]
    model, markers, offers = report["model_calls"], report["markers"], report["offers"]
    browser = report["browser"]
    waits = [row for row in report["renderer_records"] if row["kind"] == "wav" and row["text"] == TEXT]
    visible = [row for row in browser["events"] if row["kind"] == "reply"]
    wait_frames = [row for row in browser["frames"] if row["type"] == "reply-wait-audio"]
    media = browser["media"]
    nodes = browser["nodes"]
    audio = browser["audio"]
    if len(wait_frames) == len(audio) == 2 and len(browser["stops"]) == 1:
        report["browser_metrics"] = {
            "offer_to_wait_signal_ms": [
                row["signalAt"] - frame["at"] for frame, row in zip(wait_frames, audio)
            ],
            "stop_click_to_wait_pause_ms": audio[1]["pausedAt"] - browser["stops"][0],
        }
    gates.update(
        two_real_empty_action_model_calls=len(model) == len(report["requests"]) == 2
        and all(row["empty_schema"] for row in model)
        and all(row["null_action_only"] for row in report["requests"])
        and model[0].get("no_action") is True,
        genuine_model_elapsed_marker=len(markers) == len(offers) == len(model) == 2
        and all(
            marker["generation"] == offer["generation"]
            and marker["request"] == offer["request"]
            and marker["scope"] == offer["scope"]
            and offer["at"] - marker["at"] >= 2
            and marker["at"] <= call["started"] <= offer["at"] <= call["ended"]
            for marker, offer, call in zip(markers, offers, model)
        ),
        one_real_stock_idle_clip=len(waits) == 1
        and waits[0]["voice"] == VOICE
        and waits[0].get("valid_wait_wav") is True
        and waits[0]["ended"] < model[0]["started"],
        exact_primary_durable_playback=len(turns) == 2
        and turns[0]["state"] == "played"
        and bool(turns[0]["assistant"])
        and turns[0]["heard"] == len(turns[0]["assistant"])
        and all(words(turn["user"]) == words(question) for turn, question in zip(turns, QUESTIONS))
        and turns[1]["assistant"] is None
        and all(turn["action_id"] is None for turn in turns),
        no_status_or_work_journal=report["journal"]["tasks"] == report["journal"]["schedules"] == 0
        and all(TEXT not in (turn["assistant"] or "") for turn in turns),
        no_system_or_buffered_primary=browser["installed"] == 0
        and browser["buffered"] == 0
        and len(browser["audio"]) == 2
        and bool(browser["media"])
        and all(row["wireEnd"] and row["closed"] for row in browser["media"])
        and all(row["finished"] and row["signalAt"] is not None for row in browser["nodes"]),
    )
    gates["actual_exact_visible_and_heard_range"] = (
        len(visible) == 1
        and len(turns) == 2
        and bool(media)
        and turns[0]["assistant"] == visible[0]["text"]
        and all(row["range"] and row["range"]["generation"] == turns[0]["generation"] for row in media)
        and max(row["range"]["end"] for row in media) == turns[0]["heard"]
        and all(row["wireEnd"]["samples"] == row["samples"] for row in media)
        and len(media) == len(nodes)
        and all(node["finished"] is not None for node in nodes)
    )
    gates["no_wait_ack_and_primary_nonoverlap"] = (
        len(audio) == len(wait_frames) == 2
        and len(visible) == 1
        and all(row["signalAt"] is not None and row["pausedAt"] is not None for row in audio)
        and bool(nodes)
        and min(row["signalAt"] for row in nodes) >= audio[0]["pausedAt"]
        and not any(
            row["kind"] == "send-played"
            and (row["at"] < visible[0]["at"] or row["generation"] == turns[1]["generation"])
            for row in browser["events"]
        )
    )
    gates["exact_raw_model_history"] = (
        len(report["requests"]) == len(report["reviewed_asr"]) == 2
        and report["requests"][0]["users"] == [report["reviewed_asr"][0]["recognized"]]
        and report["requests"][1]["users"] == [row["recognized"] for row in report["reviewed_asr"]]
    )
    # Objective minimal content screen, not a claim of broad factual reliability.
    answer = turns[0]["assistant"].lower()
    gates["first_answer_scattering_content"] = (
        "scatter" in answer and "blue" in answer and ("light" in answer or "wavelength" in answer)
    )
    return all(gates.values())


def run(chrome, output):
    from vosk import Model, SetLogLevel

    output.mkdir(parents=True, exist_ok=False)
    report = {
        "native_recipe": {"device": "vulkan", "threads": 6, "context_size": 4096},
        "completed": False,
        "gates": {},
        "input_fixtures": [],
        "reviewed_asr": [],
        "physical_listener": False,
        "pcm_stored": False,
    }
    relay_port = None
    try:
        report["installed_offline_recipe"] = offline.installed_recipe()
        report["source_sha256"] = source_hashes()
        SetLogLevel(-1)
        vosk_model = Model(str(studio.VOSK))
        with (
            native(output, report) as (model, renderer),
            TemporaryDirectory(prefix="vance-native-wait-") as folder,
        ):
            fixtures = synthetic_questions(renderer, vosk_model, report)
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            prefs = store.account("owner")["preferences"]
            prefs["communication"] = validate_communication(prefs.get("communication", {}))
            prefs["communication"]["voice"]["stock_voice_id"] = VOICE
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1,preferences=? WHERE id='owner'", (encode(prefs),))
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                model,
                "owner",
                daily_model_calls=4,
                allow_local_only=True,
                offline=True,
            )
            lab = BrowserVoiceLab(
                pilot,
                "owner",
                port=0,
                lifetime=360,
                model=vosk_model,
                speech_renderer=renderer,
                local_reviews=True,
            )
            try:
                with (
                    observe_model(model, report),
                    patch(
                        "requests.Session.send", side_effect=AssertionError("unexpected provider")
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
                        browser_turns(lab, store, renderer, fixtures, chrome, output, report)
                        assert lab.idle.wait(10)
                        report["gates"]["no_provider"] = not outbound.called
                        report["completed"] = acceptance(report)
                    finally:
                        if lab.connection is not None:
                            lab.connection.close()
                        server.shutdown()
                        thread.join(5)
                        assert not thread.is_alive()
                report["recognizer_closed"] = (
                    lab.recognition is not None and not lab.recognition.thread.is_alive()
                )
            finally:
                pilot.close()
    finally:
        report["relay_cleanup"] = studio.confirm_port_cleanup({"relay": relay_port})
        markers = [
            json.loads(path.read_text(encoding="utf-8")) for path in output.glob("browser-ownership-*.json")
        ]
        report["chrome_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        report["sources_unchanged"] = report.get("source_sha256") == source_hashes()
        report["completed"] = (
            report["completed"]
            and all(report.get(key) for key in ("chrome_closed", "recognizer_closed", "sources_unchanged"))
            and report["relay_cleanup"]["closed"]
            and report.get("port_cleanup", {}).get("closed")
            and all(report.get("children_reaped", {}).values())
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                key: report.get(key)
                for key in (
                    "completed",
                    "gates",
                    "children_reaped",
                    "port_cleanup",
                    "chrome_closed",
                    "recognizer_closed",
                    "sources_unchanged",
                )
            },
            indent=2,
        )
    )
    assert report["completed"]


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
        run(args.chrome, output)
    finally:
        lock.close()

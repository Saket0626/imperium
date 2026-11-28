"""Installed local Kokoro producer trial against the same synthetic Pocket text.

No automatic backend selection, new model download, raw PCM storage, live
provider, user microphone or physical listener. The optional muted Chrome
arm exercises the same exact current Studio media/receipt boundary without
pretending Kokoro is a Pocket stock voice.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import gc
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
from unittest.mock import patch

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_speech import LocalSpeechError
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.supervision import RuntimeLock
from kokoro_trial_renderer import KokoroTrialRenderer
from probe_pocket_smoothness import (
    FixtureModel,
    LITERALS,
    PROMPTS,
    drift,
    grade_synthetic,
    summary,
    timing_instrument,
)
import run_shared_voice_studio as studio
from test_voice_studio_ui import until
from test_voice_studio_work_speech import histories, room
from test_voice_studio_workflow import browser


MODE = "kokoro-george-9"


def digest_file(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_engine():
    # Reuse only the already installed isolated environment. Never install or
    # load a model URL. The Kokoro and Pocket voice identities differ.
    deps = (studio.PRIVATE / "kokoro-voice-env/Lib/site-packages").resolve()
    assets = (studio.PRIVATE / "kokoro-voice-assets/kokoro-en-v0_19").resolve()
    paths = {
        "model": assets / "model.onnx",
        "tokens": assets / "tokens.txt",
        "voices": assets / "voices.bin",
        "data_dir": assets / "espeak-ng-data",
    }
    assert all(path.exists() for path in paths.values()) and deps.is_dir(), "installed assets required"
    sys.path.insert(0, str(deps))
    import numpy
    import sherpa_onnx

    assert (
        sherpa_onnx.__version__ == "1.12.40"
        and numpy.__version__ == "2.4.6"
        and Path(sherpa_onnx.__file__).resolve().is_relative_to(deps)
        and Path(numpy.__file__).resolve().is_relative_to(deps)
    ), "exact installed native package versions required"
    config = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(**{k: str(v) for k, v in paths.items()}),
            num_threads=4,
            provider="cpu",
        ),
        max_num_sentences=1,
    )
    assert config.validate()
    fixed = {name: digest_file(path) for name, path in paths.items() if name != "data_dir"}
    data_digest = sha256()
    for path in sorted(paths["data_dir"].rglob("*")):
        if path.is_file():
            data_digest.update(path.relative_to(paths["data_dir"]).as_posix().encode())
            data_digest.update(bytes.fromhex(digest_file(path)))
    fixed["data_dir_tree_digest"] = data_digest.hexdigest()
    started = time.perf_counter()
    engine = sherpa_onnx.OfflineTts(config)
    return engine, {
        "sherpa_onnx": sherpa_onnx.__version__,
        "numpy": numpy.__version__,
        "assets_sha256": fixed,
        "speaker_id": 9,
        "num_threads": 4,
        "sample_rate": engine.sample_rate,
        "load_ms": (time.perf_counter() - started) * 1000,
    }


def normalized(record, text):
    assert record["text"] == text
    assert record["worker_complete"] and record["consumer_complete"] and record["callback_return_parity"]
    assert record["error"] is None and record["peak"] >= 300
    frames, callbacks = record["frames"], record["callbacks"]
    assert frames and callbacks and all(0 < item["samples"] <= 2048 for item in frames)
    total = sum(item["samples"] for item in frames)
    assert total == sum(item["samples"] for item in callbacks)
    elapsed = record["consumer_exit_ms"]
    span = frames[-1]["ms"] - frames[0]["ms"]
    return {
        **record,
        "complete": True,
        "voice": MODE,
        "samples": total,
        "audio_ms": total / 24,
        "first_callback_ms": callbacks[0]["ms"],
        "first_callback_fraction": callbacks[0]["samples"] / total,
        "first_pcm_ms": frames[0]["ms"],
        "elapsed_ms": elapsed,
        "request_audio_to_wall_ratio": (total / 24) / max(1, elapsed),
        "sustained_audio_to_wall_ratio": (((total - frames[0]["samples"]) / 24) / span if span > 1 else None),
        "frame_gap_ms": summary([b["ms"] - a["ms"] for a, b in zip(frames, frames[1:])]),
    }


def direct(renderer, text, stop, retained=None):
    index = len(renderer.records)
    for frame in renderer.stream(text, current=lambda: not stop.is_set()):
        if retained is not None:
            assert len(retained) + len(frame) <= 960_000
            retained.extend(frame)
    assert renderer.wait_idle(2) and len(renderer.records) == index + 1
    return normalized(renderer.records[index], text)


def cancellation(renderer, stop, *, pre_first):
    """Measure consumer retirement separately from the native worker slot."""
    active = Event()
    active.set()
    index = len(renderer.records)
    literal = LITERALS["long"]

    def current():
        return active.is_set() and not stop.is_set()

    def consume():
        try:
            return list(renderer.stream(literal, current=current))
        except LocalSpeechError as exc:
            assert str(exc) == "stale-local-speech", str(exc)
            return None

    if pre_first:
        with ThreadPoolExecutor(1) as pool:
            task = pool.submit(consume)
            try:
                deadline = time.perf_counter() + 2
                while len(renderer.records) <= index or renderer.records[index]["worker_started_ms"] is None:
                    assert time.perf_counter() < deadline, "native worker did not start"
                    time.sleep(0.005)
                # A single deliberate stop while the native engine is active,
                # not a sleep used to hide a completion.
                time.sleep(0.05)
                record = renderer.records[index]
                assert not record["frames"] and not record["callbacks"], (
                    "native completed before pre-first gate"
                )
                cancel_started = time.perf_counter()
                active.clear()
                assert task.result(timeout=1) is None
                consumer_ms = (time.perf_counter() - cancel_started) * 1000
            finally:
                active.clear()
    else:
        stream = renderer.stream(literal, current=current)
        assert next(stream)
        cancel_started = time.perf_counter()
        active.clear()
        try:
            next(stream)
        except LocalSpeechError as exc:
            assert str(exc) == "stale-local-speech"
        else:
            raise AssertionError("retired trial emitted late media")
        finally:
            stream.close()
        consumer_ms = (time.perf_counter() - cancel_started) * 1000

    # Slot ownership is conservative: a later request cannot overlap until
    # actual native return. The synthetic contract tests prove rejection
    # when busy; here observe actual native release without a race-prone
    # additional synthesis call.
    observed_busy = not renderer.wait_idle(0)
    assert renderer.wait_idle(5), "native worker release unverified"
    release_ms = (time.perf_counter() - cancel_started) * 1000
    record = renderer.records[index]
    assert record["retired"] and not record["consumer_complete"]
    assert len(record["frames"]) == (0 if pre_first else 1)
    replacement = direct(renderer, "Ready.", stop)
    return {
        "case": "before-first-callback" if pre_first else "after-first-frame",
        "consumer_cancel_return_ms": consumer_ms,
        "worker_release_observation_ms": release_ms,
        "post_cancel_busy_observed": observed_busy,
        "retired_frames_exposed_before_stop": len(record["frames"]),
        "completion_ack_after_stop": False,
        "retired_record": record,
        "fresh_replacement": replacement,
    }


@contextmanager
def browser_room(chrome, output, renderer):
    with TemporaryDirectory(prefix="vance-kokoro-smoothness-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register(
            "owner",
            "+13125550101",
            "+13125550102",
            "123456",
            "America/Chicago",
            sms_provider="bandwidth",
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        store.set_preferences("owner", {"communication": {"voice": {"language": "en-US", "speed": 1.0}}})
        pilot = build_owner_pilot(
            {"state_directory": folder},
            store,
            FixtureModel(),
            "owner",
            daily_model_calls=20,
            allow_local_only=True,
        )
        try:
            with (
                room(pilot, renderer) as lab,
                browser(chrome, output, profile_prefix="vance-kokoro-smoothness-") as (rpc, js, click, _shot),
            ):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                    ),
                    seconds=30,
                )
                click("#setup-skip")
                until(
                    lambda: js("!!neuralKey&&neuralStreaming&&el('neural').checked&&el('speak').checked"),
                    seconds=20,
                )
                assert js("stockVoiceState===null"), "Kokoro must not impersonate a Pocket stock identity"
                js(timing_instrument())
                rpc(
                    "Runtime.evaluate",
                    expression="window.VancePcmSpeech.prepare()",
                    userGesture=True,
                    returnByValue=True,
                )
                until(lambda: js("window.VancePcmSpeech.ready()"), seconds=15)
                yield rpc, js, store
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=20,
                )
                assert renderer.wait_idle(5)
                with store.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
        finally:
            pilot.close()


def browser_trial(renderer, opened, literal):
    rpc, js, store = opened
    text = LITERALS[literal]
    previous = len(histories(store))
    index = len(renderer.records)
    wire_offset, worklet_offset = js("[window.fixturePcmWires.length,window.fixtureWorklets.length]")
    until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
    js(f"document.getElementById('text').value={json.dumps(PROMPTS[literal])}")
    rpc(
        "Runtime.evaluate",
        expression="document.getElementById('send').click()",
        userGesture=True,
        returnByValue=True,
    )
    until(
        lambda: (
            len(histories(store)) == previous + 1
            and histories(store)[-1] == ("played", len(text), text)
            and js("document.getElementById('status').textContent==='Ready.'")
        ),
        seconds=45,
    )
    assert renderer.wait_idle(5)
    wires = js("window.fixturePcmWires")[wire_offset:]
    worklets = js("window.fixtureWorklets")[worklet_offset:]
    assert len(renderer.records[index:]) == len(wires) == len(worklets) == 1
    native = normalized(renderer.records[index], text)
    wire, worklet = wires[0], worklets[0]
    assert wire["header"]["start"] == 0 and wire["header"]["end"] == len(text)
    assert wire["header"]["sample_rate"] == 24000 and wire["header"]["format"] == "pcm16le"
    assert not wire["badSequence"] and wire["end"] == {"frames": wire["frames"], "samples": wire["samples"]}
    assert native["samples"] == wire["samples"] == worklet["postedSamples"] == worklet["finished"]["samples"]
    assert wire["frames"] == worklet["postedFrames"] == len(native["frames"])
    assert worklet["playing"] and worklet["signal"] and not worklet["errors"] and worklet["disconnected"]
    assert js(
        f"heard==={len(text)}&&neuralStream===null&&!replyIsPlaying()&&window.fixtureUnexpectedMedia===0"
    )
    metrics = js("JSON.parse(document.getElementById('metrics').textContent).at(-1)")
    for key in ("stream_first_rendered_signal_ms", "synthesis_request_to_end_event_ms", "stream_underrun_ms"):
        assert isinstance(metrics[key], (int, float)) and metrics[key] >= 0
    return {
        "native": native,
        "browser_wires": wires,
        "worklets": worklets,
        "event_metrics": metrics,
        "exact_played_receipt": True,
        "native_to_wire_relative": drift(native["frames"], wire["arrivals"]),
        "wire_to_worklet_relative": drift(wire["arrivals"], worklet["posts"]),
    }


def browser_stop(renderer, opened):
    rpc, js, store = opened
    previous = histories(store)
    index = len(renderer.records)
    worklet_offset = js("window.fixtureWorklets.length")
    until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
    js("document.getElementById('text').value='Repeat that'")
    rpc(
        "Runtime.evaluate",
        expression="document.getElementById('send').click()",
        userGesture=True,
        returnByValue=True,
    )
    until(
        lambda: js(
            "neuralStream!==null&&replyIsPlaying()&&Number.isFinite(sample?.stream_first_rendered_signal_ms)&&sample.synthesis_request_to_end_event_ms===null"
        ),
        seconds=20,
    )
    rpc(
        "Runtime.evaluate",
        expression="document.getElementById('stop').click()",
        userGesture=True,
        returnByValue=True,
    )
    until(
        lambda: js(
            "document.getElementById('status').textContent==='Paused. Pending work has not been cancelled.'&&neuralStream===null&&!replyIsPlaying()"
        ),
        seconds=10,
    )
    assert renderer.wait_idle(5)
    assert len(renderer.records[index:]) == 1
    record = renderer.records[index]
    assert record["text"] == previous[-1][2]
    worklets = js("window.fixtureWorklets")[worklet_offset:]
    metrics = js("JSON.parse(document.getElementById('metrics').textContent).at(-1)")
    assert worklets and all(item["stopPosted"] and item["disconnected"] for item in worklets)
    assert metrics["interrupted"] is True and metrics["synthesis_request_to_end_event_ms"] is None
    assert histories(store) == previous and js(f"heard<{len(previous[-1][2])}")
    return {
        "stop_event_metrics": metrics,
        "worklets": worklets,
        "native_record": record,
        "unchanged_durable_turns": True,
        "no_complete_playback_ack": True,
    }


def run(args, output, stop):
    report = {
        "complete": False,
        "mode": MODE,
        "rounds": args.rounds,
        "browser_requested": args.browser,
        "voice_match_to_pocket": False,
        "literal_text": LITERALS,
        "physical_listener": False,
        "spend": 0,
        "external_provider_calls": 0,
        "rows": [],
        "evidence": "actual installed local Kokoro native callbacks; fixture text; optional muted browser exact media/receipt; timing metadata only",
    }
    retained = []

    def save(**updates):
        report.update(updates)
        (output / "partial-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    def add(path, literal, round_number, result):
        row = {
            "mode": MODE,
            "path": path,
            "literal": literal,
            "round": round_number,
            "complete": True,
            **result,
        }
        report["rows"].append(row)
        save()
        native = row["native"]
        print(
            json.dumps(
                {
                    "path": path,
                    "literal": literal,
                    "round": round_number,
                    "first_callback_ms": native["first_callback_ms"],
                    "first_fraction": native["first_callback_fraction"],
                    "first_pcm_ms": native["first_pcm_ms"],
                    "elapsed_ms": native["elapsed_ms"],
                    "audio_ms": native["audio_ms"],
                    "request_audio_to_wall_ratio": native["request_audio_to_wall_ratio"],
                    "browser_underrun_ms": row.get("event_metrics", {}).get("stream_underrun_ms"),
                }
            ),
            flush=True,
        )
        return row

    save()
    engine = renderer = None
    try:
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
        ) as outbound:
            engine, engine_meta = load_engine()
            renderer = KokoroTrialRenderer(engine)
            save(engine=engine_meta)
            save(warmup=direct(renderer, "Ready.", stop))
            for round_number in range(1, args.rounds + 1):
                for literal in tuple(LITERALS) if round_number % 2 else tuple(reversed(LITERALS)):
                    samples = bytearray() if args.vosk else None
                    row = add(
                        "direct",
                        literal,
                        round_number,
                        {"native": direct(renderer, LITERALS[literal], stop, samples)},
                    )
                    if samples is not None:
                        retained.append((row, samples))
            save(cancel_before_first=cancellation(renderer, stop, pre_first=True))
            save(cancel_after_first=cancellation(renderer, stop, pre_first=False))
            if args.browser:
                # One short/long pair and Stop. Never overlap the native
                # worker with another model or browser run from this probe.
                with browser_room(args.chrome, output, renderer) as opened:
                    for literal in LITERALS:
                        add("browser", literal, 1, browser_trial(renderer, opened, literal))
                    save(browser_stop=browser_stop(renderer, opened))
                markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
                assert (
                    len(markers) == 1
                    and markers[0]["verified_closed"]
                    and markers[0]["body_state"] == "completed"
                )
                if markers[0]["mechanism"] == "windows-child-job":
                    assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
                save(browser_owned_closed=True)
            assert outbound.call_count == 0
        assert renderer.wait_idle(5)
        save(native_worker_idle_verified=True)
    except BaseException as exc:
        save(
            failure_type=type(exc).__name__,
            retired_worker_idle=renderer.wait_idle(0) if renderer is not None else None,
            failed_renderer_records=renderer.records if renderer is not None else [],
        )
        raise
    finally:
        del renderer, engine
        gc.collect()

    if args.vosk:
        try:
            save(local_word_error_screen=grade_synthetic(retained))
        finally:
            for _, pcm in retained:
                pcm.clear()
    save(complete=True)
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, choices=(1, 2), default=2)
    parser.add_argument("--vosk", action="store_true")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    output = studio.private_file(args.out)
    output.mkdir()
    with ExitStack() as guards:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        with stop_event() as stop:
            run(args, output, stop)


if __name__ == "__main__":
    main()

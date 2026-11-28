"""Matched installed Pocket float32/int8 producer timing and muted browser probe.

No user microphone, cloud, paid inference, stored audio, or physical listener.
Native PCM is read only through the existing renderer; durable data is timing,
frame sizes and aggregate counts. Optional local Vosk grades use bounded
in-memory direct-trial synthetic audio, after native synthesis has stopped.
"""

import argparse
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
import math
from pathlib import Path
import statistics
import struct
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.supervision import RuntimeLock
import run_shared_voice_studio as studio
from test_voice_studio_pocket_repeat import ANSWER, INSTRUMENT
from test_voice_studio_ui import until
from test_voice_studio_work_speech import histories, room
from test_voice_studio_workflow import browser


LITERALS = {
    "short": "The copper telescope mount is sturdy.",
    "long": ANSWER,
}
PROMPTS = {
    "short": "What do you think of this copper telescope mount?",
    "long": "What do you think about keeping a star centered with a copper telescope mount?",
}


def summary(values):
    data = sorted(values)
    return {
        "n": len(data),
        "median": statistics.median(data) if data else None,
        "p95_nearest_rank": data[math.ceil(len(data) * 0.95) - 1] if data else None,
        "max": data[-1] if data else None,
    }


class TimedPocket(PocketSpeech):
    def __init__(self, port, bank):
        super().__init__(port, stock_bank=bank)
        self.records = []

    def stream(self, text, *, current, _preview_voice=None):
        started = time.perf_counter()
        frames = []
        peak = malformed = 0
        complete = False
        failure = None
        selected = self.stock_voice
        try:
            for frame in super().stream(text, current=current, _preview_voice=_preview_voice):
                frames.append({"ms": (time.perf_counter() - started) * 1000, "samples": len(frame) // 2})
                if not len(frame) or len(frame) > 4096 or len(frame) % 2:
                    malformed += 1
                    raise AssertionError("fixture observed malformed PCM")
                peak = max(peak, max(abs(v[0]) for v in struct.iter_unpack("<h", frame)))
                yield frame
            complete = True
        except LocalSpeechError as error:
            failure = str(error)
            raise
        except GeneratorExit:
            failure = "generator-retired"
            raise
        finally:
            elapsed = (time.perf_counter() - started) * 1000
            totals = sum(item["samples"] for item in frames)
            first = frames[0] if frames else None
            last = frames[-1] if frames else None
            self.records.append(
                {
                    "text": text,
                    "voice": selected,
                    "complete": complete,
                    "failure": failure,
                    "frames": frames,
                    "samples": totals,
                    "peak": peak,
                    "malformed": malformed,
                    "elapsed_ms": elapsed,
                    "audio_ms": totals / 24,
                    "first_pcm_ms": first["ms"] if first else None,
                    "request_audio_to_wall_ratio": (totals / 24) / max(elapsed, 1),
                    "sustained_audio_to_wall_ratio": (
                        ((totals - first["samples"]) / 24) / (last["ms"] - first["ms"])
                        if first and last["ms"] - first["ms"] > 1
                        else None
                    ),
                    "frame_gap_ms": summary([b["ms"] - a["ms"] for a, b in zip(frames, frames[1:])]),
                }
            )


@contextmanager
def native(mode, stop, closed):
    studio.validate_pocket(stop)
    port = studio.ports(1)[0]
    child = None
    flags = ["--quantize"] if mode == "int8" else []
    try:
        child = studio.start_process(
            [
                str(studio.POCKET_EXE),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--config",
                str(studio.POCKET_CONFIG),
                "--default-voice",
                str(studio.POCKET_VOICE),
                *flags,
            ],
            studio.isolated_environment(),
        )
        studio.wait_until(lambda: studio.pocket_health(port), [child], stop, 45, "local-speech-not-ready")
        yield port
    finally:
        studio.stop_process(child, timeout=12)
        closed.update(
            returncode=child.poll() if child is not None else None,
            port_closed=studio.socket_closed(port),
            child_exited=child is not None and child.poll() is not None,
        )
        if child is not None and not (closed["port_closed"] and closed["child_exited"]):
            # Abort the entire study; never start another process after an
            # unverified owned cleanup.
            raise studio.StudioError("owned-smoothness-speech-cleanup-unverified")


def validate_record(row, text):
    assert (
        row["text"] == text
        and row["voice"] == "pocket-alba"
        and row["complete"]
        and row["samples"] > 0
        and row["peak"] >= 300
        and row["malformed"] == 0
        and row["failure"] is None
    ), {k: v for k, v in row.items() if k != "frames"}
    return row


def direct(speech, text, stop, retained=None):
    index = len(speech.records)
    for frame in speech.stream(text, current=lambda: not stop.is_set()):
        if retained is not None:
            assert len(retained) + len(frame) <= 960_000, "bounded synthetic grade input"
            retained.extend(frame)
    assert len(speech.records) == index + 1
    return validate_record(speech.records[index], text)


def timing_instrument():
    """Add only metadata timing to the previously verified transparent probe."""
    replacements = {
        "const record={header:null,end:null,frames:0": "const started=performance.now();const record={arrivals:[],end_ms:null,header:null,end:null,frames:0",
        "if(value.type==='speech-end')record.end={frames:value.frames,samples:value.samples};": "if(value.type==='speech-end'){record.end={frames:value.frames,samples:value.samples};record.end_ms=performance.now()-started;}",
        "record.frames++;record.samples+=(data.byteLength-4)/2;": "record.arrivals.push({ms:performance.now()-started,samples:(data.byteLength-4)/2});record.frames++;record.samples+=(data.byteLength-4)/2;",
        "const record={postedFrames:0,postedSamples:0": "const started=performance.now();const record={posts:[],playing_ms:null,signal_ms:null,finished_ms:null,postedFrames:0,postedSamples:0",
        "record.postedFrames++;record.postedSamples+=data.samples.length;": "record.posts.push({ms:performance.now()-started,samples:data.samples.length});record.postedFrames++;record.postedSamples+=data.samples.length;",
        "if(data.type==='playing')record.playing=true;": "if(data.type==='playing'){record.playing=true;record.playing_ms=performance.now()-started;}",
        "if(data.type==='signal')record.signal=true;": "if(data.type==='signal'){record.signal=true;record.signal_ms=performance.now()-started;}",
        "if(data.type==='finished')record.finished={samples:data.samples,underrun_samples:data.underrun_samples};": "if(data.type==='finished'){record.finished={samples:data.samples,underrun_samples:data.underrun_samples};record.finished_ms=performance.now()-started;}",
    }
    source = INSTRUMENT
    for old, new in replacements.items():
        assert source.count(old) == 1, "known timing instrumentation anchor changed"
        source = source.replace(old, new)
    return source


def drift(source, destination):
    """Relative arrival drift, not absolute cross-clock/network latency."""
    assert [f["samples"] for f in source] == [f["samples"] for f in destination]
    diffs = [
        (b["ms"] - destination[0]["ms"]) - (a["ms"] - source[0]["ms"])
        for a, b in zip(source, destination, strict=True)
    ]
    return {"relative_ms": summary(diffs), "min": min(diffs), "last": diffs[-1]}


class FixtureModel:
    def __init__(self):
        self.calls = 0

    def respond(self, **context):
        prompt = context["history"][-1]["content"]
        literal = next(key for key, value in PROMPTS.items() if value == prompt)
        self.calls += 1
        return {"reply": LITERALS[literal], "action": None}, {"total_tokens": 1}


@contextmanager
def browser_room(chrome, output, speech):
    with TemporaryDirectory(prefix="vance-pocket-smoothness-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        store.set_preferences(
            "owner",
            {
                "communication": {
                    "voice": {
                        "stock_voice_id": "pocket-alba",
                        "language": "en-US",
                        "speed": 1.0,
                    }
                }
            },
        )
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
                room(pilot, speech) as lab,
                browser(chrome, output, profile_prefix="vance-smoothness-chrome-") as (
                    rpc,
                    js,
                    click,
                    _screenshot,
                ),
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
                    lambda: js(
                        "stockVoiceState?.active==='pocket-alba'&&document.getElementById('neural').checked&&document.getElementById('speak').checked"
                    ),
                    seconds=20,
                )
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
                with store.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
        finally:
            pilot.close()


def browser_trial(speech, room_state, literal):
    rpc, js, store = room_state
    text = LITERALS[literal]
    previous = len(histories(store))
    native_offset = len(speech.records)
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
    native_records = speech.records[native_offset:]
    wires = js("window.fixturePcmWires")[wire_offset:]
    worklets = js("window.fixtureWorklets")[worklet_offset:]
    assert len(native_records) == len(wires) == len(worklets) == 1, "single exact sentence must be one wire"
    rendered = validate_record(native_records[0], text)
    wire, worklet = wires[0], worklets[0]
    assert wire["header"]["start"] == 0 and wire["header"]["end"] == len(text)
    assert wire["header"]["sample_rate"] == 24000 and wire["header"]["format"] == "pcm16le"
    assert not wire["badSequence"] and wire["end"] == {"frames": wire["frames"], "samples": wire["samples"]}
    assert (
        rendered["samples"] == wire["samples"] == worklet["postedSamples"] == worklet["finished"]["samples"]
    )
    assert wire["frames"] == worklet["postedFrames"] == len(rendered["frames"])
    assert worklet["playing"] and worklet["signal"] and not worklet["errors"] and worklet["disconnected"]
    assert js(
        f"heard==={len(text)}&&neuralStream===null&&!replyIsPlaying()&&window.fixtureUnexpectedMedia===0"
    )
    metrics = js("JSON.parse(document.getElementById('metrics').textContent).at(-1)")
    for key in ("stream_first_rendered_signal_ms", "synthesis_request_to_end_event_ms", "stream_underrun_ms"):
        assert isinstance(metrics[key], (int, float)) and metrics[key] >= 0, (key, metrics)
    return {
        "native": rendered,
        "browser_wires": wires,
        "worklets": worklets,
        "event_metrics": metrics,
        "native_to_wire_relative": drift(rendered["frames"], wire["arrivals"]),
        "wire_to_worklet_relative": drift(wire["arrivals"], worklet["posts"]),
        "exact_played_receipt": True,
    }


def grade_synthetic(retained):
    # Only synthetic direct trials, verified installed local model; no
    # transcript/PCM written. ASR word errors are a screen, not listener ratings.
    import audioop
    from grade_pocket_stock_voices import edit_distance, words
    from vosk import KaldiRecognizer, Model, SetLogLevel

    if not studio.VOSK.is_dir():
        return {"available": False, "reason": "installed-local-vosk-missing"}
    SetLogLevel(-1)
    model = Model(str(studio.VOSK))
    rows = []
    for row, pcm in retained:
        pcm16 = audioop.ratecv(pcm, 2, 1, 24000, 16000, None)[0]
        decoder = KaldiRecognizer(model, 16000)
        parts = []
        for offset in range(0, len(pcm16), 3200):
            if decoder.AcceptWaveform(pcm16[offset : offset + 3200]):
                parts.append(json.loads(decoder.Result())["text"])
        parts.append(json.loads(decoder.FinalResult())["text"])
        expected = words(LITERALS[row["literal"]])
        rows.append(
            {
                "mode": row["mode"],
                "literal": row["literal"],
                "round": row["round"],
                "words": len(expected),
                "errors": edit_distance(expected, words(" ".join(parts))),
            }
        )
        pcm.clear()
    return {"available": True, "rows": rows, "transcripts_stored": False}


def aggregate(rows):
    complete = [row for row in rows if row["complete"]]
    groups = {}
    for mode in ("float32-default", "int8"):
        for path in ("direct", "browser"):
            for literal in LITERALS:
                chosen = [
                    row
                    for row in complete
                    if (row["mode"], row["path"], row["literal"]) == (mode, path, literal)
                ]
                if not chosen:
                    continue
                group = {
                    key: summary([row["native"][key] for row in chosen if row["native"][key] is not None])
                    for key in (
                        "audio_ms",
                        "first_pcm_ms",
                        "elapsed_ms",
                        "request_audio_to_wall_ratio",
                        "sustained_audio_to_wall_ratio",
                    )
                }
                if path == "browser":
                    group.update(
                        {
                            key: summary([row["event_metrics"][key] for row in chosen])
                            for key in (
                                "stream_first_rendered_signal_ms",
                                "stream_underrun_ms",
                                "synthesis_request_to_end_event_ms",
                            )
                        }
                    )
                    group["relative_native_to_wire_p95_ms"] = summary(
                        [row["native_to_wire_relative"]["relative_ms"]["p95_nearest_rank"] for row in chosen]
                    )
                    group["relative_wire_to_worklet_p95_ms"] = summary(
                        [row["wire_to_worklet_relative"]["relative_ms"]["p95_nearest_rank"] for row in chosen]
                    )
                groups[f"{mode}/{path}/{literal}"] = group
    return groups


def run(args, output, stop):
    root = Path(__file__).resolve().parent.parent
    lab_dir = root / "prototype/imperium/pilot/voice_lab"
    hashes = {
        file: sha256((lab_dir / file).read_bytes()).hexdigest()
        for file in ("speech-worklet.js", "speech-stream.js", "voice.js")
    }
    report = {
        "complete": False,
        "spend": 0,
        "external_provider_calls": 0,
        "physical_listener": False,
        "voice": "pocket-alba",
        "rounds": args.rounds,
        "direct_only": args.direct_only,
        "literal_text": LITERALS,
        "source_sha256": hashes,
        "sidecars": {},
        "warmups": {},
        "rows": [],
        "mode_order": args.order.split(","),
        "evidence": "actual pinned native Pocket PCM; optional actual muted Chromium drain/receipt; timing/size only; fixture text, no microphone or real listener",
    }
    retained = []

    def save(**kw):
        report.update(kw)
        report["summary"] = aggregate(report["rows"])
        (output / "partial-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    def record(row):
        report["rows"].append(row)
        save()
        print(
            json.dumps(
                {
                    "mode": row["mode"],
                    "path": row["path"],
                    "literal": row["literal"],
                    "round": row["round"],
                    "native_ms": row["native"]["elapsed_ms"],
                    "first_pcm_ms": row["native"]["first_pcm_ms"],
                    "sustained_ratio": row["native"]["sustained_audio_to_wall_ratio"],
                    "browser_underrun_ms": row.get("event_metrics", {}).get("stream_underrun_ms"),
                }
            ),
            flush=True,
        )

    assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE)
    assert "pocket-alba" in assets, "verified local stock Alba required"
    save()
    with patch("requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")) as outbound:
        for mode in report["mode_order"]:
            if stop.is_set():
                raise studio.StudioStopped
            closed = report["sidecars"][mode] = {"flags": ["--quantize"] if mode == "int8" else []}
            mode_output = output / mode
            mode_output.mkdir()
            try:
                with StockVoiceBank(assets) as bank, native(mode, stop, closed) as port:
                    speech = TimedPocket(port, bank)
                    speech.select_stock_voice("pocket-alba")
                    report["warmups"][mode] = direct(speech, "Ready.", stop)
                    save()
                    # Fast consumer phase has NO browser process, giving a
                    # clean producer reference. Each mode uses identical
                    # paired inputs; reverse literals in alternate rounds.
                    for round_index in range(args.rounds):
                        for literal in tuple(LITERALS) if round_index % 2 == 0 else tuple(reversed(LITERALS)):
                            pcm = bytearray() if args.vosk else None
                            native_result = direct(speech, LITERALS[literal], stop, pcm)
                            row = {
                                "mode": mode,
                                "path": "direct",
                                "literal": literal,
                                "round": round_index + 1,
                                "complete": True,
                                "native": native_result,
                            }
                            if pcm is not None:
                                retained.append((row, pcm))
                            record(row)
                    if not args.direct_only:
                        with browser_room(args.chrome, mode_output, speech) as opened:
                            for round_index in range(args.rounds):
                                for literal in (
                                    tuple(LITERALS) if round_index % 2 == 0 else tuple(reversed(LITERALS))
                                ):
                                    if stop.is_set():
                                        raise studio.StudioStopped
                                    result = browser_trial(speech, opened, literal)
                                    record(
                                        {
                                            "mode": mode,
                                            "path": "browser",
                                            "literal": literal,
                                            "round": round_index + 1,
                                            "complete": True,
                                            **result,
                                        }
                                    )
                        markers = [
                            json.loads(path.read_text())
                            for path in mode_output.glob("browser-ownership-*.json")
                        ]
                        assert (
                            len(markers) == 1
                            and markers[0]["verified_closed"]
                            and markers[0]["body_state"] == "completed"
                        )
                        if markers[0]["mechanism"] == "windows-child-job":
                            assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
                        closed["browser_verified_closed"] = True
                    closed["asset_requests"] = bank.served_counts()
                save()
            except BaseException as exc:
                # Preserve prior completed rows and exact cleanup metadata,
                # stop; never silently replace int8 with default.
                save(mode_failed=mode, failure_type=type(exc).__name__)
                raise
        assert outbound.call_count == 0
    if args.vosk:
        try:
            report["local_word_error_screen"] = grade_synthetic(retained)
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
    parser.add_argument("--direct-only", action="store_true")
    parser.add_argument("--vosk", action="store_true")
    parser.add_argument(
        "--order", choices=("float32-default,int8", "int8,float32-default"), default="float32-default,int8"
    )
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
        lifetime = WindowsLifetime()
        guards.callback(lifetime.close)
        with stop_event() as stop:
            run(args, output, stop)


if __name__ == "__main__":
    main()

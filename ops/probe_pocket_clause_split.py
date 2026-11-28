"""Matched exact Pocket sentence vs isolated natural clause split trial.

No production planner change, model calls, providers, mic, stored audio,
or physical listener. Browser-only candidate injection is a fixture,
not a selectable runtime mode.
"""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.supervision import RuntimeLock
import probe_pocket_smoothness as pocket
import run_shared_voice_studio as studio
from test_voice_studio_ui import until
from test_voice_studio_work_speech import histories


TEXT = pocket.LITERALS["long"]
# Native direct probe uses the exact tested ASCII offsets from the source
# planner fixture, not a second unvalidated Unicode/alias planner.
SPLIT = 38
MODES = ("float32-default", "int8")
ARMS = ("sentence", "clause")
BASE_INSTRUMENT = pocket.timing_instrument


def segments(arm):
    assert len(TEXT) == 140 and TEXT[:SPLIT] == "The copper telescope mount is sturdy, "
    return [TEXT] if arm == "sentence" else [TEXT[:SPLIT], TEXT[SPLIT:]]


def direct_trial(speech, arm, stop, retained=None):
    native = [pocket.direct(speech, text, stop, retained) for text in segments(arm)]
    return {
        "native": native,
        "requests": len(native),
        "first_pcm_ms": native[0]["first_pcm_ms"],
        "total_producer_wall_ms": sum(row["elapsed_ms"] for row in native),
        "audio_ms": sum(row["audio_ms"] for row in native),
        "max_native_frame_gap_ms": max(row["frame_gap_ms"]["max"] or 0 for row in native),
        # This is serial fast consumption, not browser playback: later
        # request first-PCM time would also be a new interphrase gap because
        # production starts the next request only after prior drain.
        "subsequent_first_pcm_ms": [row["first_pcm_ms"] for row in native[1:]],
    }


def timed_instrument():
    source = BASE_INSTRUMENT()
    replacements = {
        "const record={arrivals:[]": "const record={start_at:started,arrivals:[]",
        "const record={posts:[]": "const record={start_at:started,posts:[]",
        "window.fixtureUnexpectedMedia=0;": "window.fixtureUnexpectedMedia=0;window.fixturePlayedAcks=[];",
        "const NativeSocket=window.WebSocket;": (
            "const NativeSocket=window.WebSocket;const nativeSend=NativeSocket.prototype.send;"
            # Session socket already exists when instrumentation is added.
            # Observe only its played frame's safe metadata, no raw payload.
            "NativeSocket.prototype.send=function(data){try{if(new URL(this.url).pathname==='/session'&&typeof data==='string'){"
            "const value=JSON.parse(data);if(value.type==='played')window.fixturePlayedAcks.push("
            "{heard:value.heard,complete:value.complete===true});}}catch{}return nativeSend.call(this,data);};"
        ),
    }
    for old, new in replacements.items():
        assert source.count(old) == 1
        source = source.replace(old, new)
    return source


def install_candidate(js):
    source = Path(__file__).with_name("phrase_clause_candidate.js").read_text(encoding="utf-8")
    # The real production planner remains the baseline. The fixture-only
    # postprocessing is gated by a disposable page variable per arm.
    js(
        "(()=>{const existing=speechChunks;window.fixtureClauseCandidate=false;"
        + source
        + "speechChunks=(...args)=>{const chunks=existing(...args);"
        "return window.fixtureClauseCandidate?phraseClauseChunks(chunks):chunks;};})()"
    )


def browser_trial(speech, opened, arm):
    rpc, js, store = opened
    js(f"window.fixtureClauseCandidate={'true' if arm == 'clause' else 'false'}")
    previous = len(histories(store))
    native_offset = len(speech.records)
    wire_offset, worklet_offset, ack_offset = js(
        "[window.fixturePcmWires.length,window.fixtureWorklets.length,window.fixturePlayedAcks.length]"
    )
    until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
    js(f"document.getElementById('text').value={json.dumps(pocket.PROMPTS['long'])}")
    rpc(
        "Runtime.evaluate",
        expression="document.getElementById('send').click()",
        userGesture=True,
        returnByValue=True,
    )
    until(
        lambda: (
            len(histories(store)) == previous + 1
            and histories(store)[-1] == ("played", len(TEXT), TEXT)
            and js("document.getElementById('status').textContent==='Ready.'")
        ),
        seconds=60,
    )
    native = speech.records[native_offset:]
    wires = js("window.fixturePcmWires")[wire_offset:]
    worklets = js("window.fixtureWorklets")[worklet_offset:]
    acks = js("window.fixturePlayedAcks")[ack_offset:]
    expected = segments(arm)
    assert len(native) == len(wires) == len(worklets) == len(expected)
    next_offset = 0
    exact_acks = []
    for row, wire, worklet, segment in zip(native, wires, worklets, expected, strict=True):
        pocket.validate_record(row, segment)
        header = wire["header"]
        start, end = next_offset, next_offset + len(segment)
        assert (header["start"], header["end"]) == (start, end)
        assert TEXT[start:end] == segment and header["sample_rate"] == 24000 and header["format"] == "pcm16le"
        assert not wire["badSequence"] and wire["end"] == {
            "frames": wire["frames"],
            "samples": wire["samples"],
        }
        assert row["samples"] == wire["samples"] == worklet["postedSamples"] == worklet["finished"]["samples"]
        assert wire["frames"] == worklet["postedFrames"] == len(row["frames"])
        assert worklet["playing"] and worklet["signal"] and not worklet["errors"] and worklet["disconnected"]
        exact_acks.append({"heard": end, "complete": False})
        next_offset = end
    exact_acks.append({"heard": len(TEXT), "complete": True})
    assert next_offset == len(TEXT) and acks == exact_acks, (acks, exact_acks)
    assert js(
        f"heard==={len(TEXT)}&&neuralStream===null&&!replyIsPlaying()&&window.fixtureUnexpectedMedia===0"
    )
    metrics = js("JSON.parse(document.getElementById('metrics').textContent).at(-1)")
    for key in ("stream_first_rendered_signal_ms", "synthesis_request_to_end_event_ms", "stream_underrun_ms"):
        assert isinstance(metrics[key], (int, float)) and metrics[key] >= 0
    interphrase = [
        max(0, b["start_at"] + b["signal_ms"] - (a["start_at"] + a["finished_ms"]))
        for a, b in zip(worklets, worklets[1:])
    ]
    return {
        "native": native,
        "browser_wires": wires,
        "worklets": worklets,
        "played_acks": acks,
        "event_metrics": metrics,
        "exact_played_receipt": True,
        "requests": len(native),
        "audio_ms": sum(row["audio_ms"] for row in native),
        "interphrase_gap_ms": interphrase,
        # Aggregate worklet underrun alone hides the new request-on-drain
        # startup pauses. Compare this explicit combined outcome instead.
        "combined_gap_ms": metrics["stream_underrun_ms"] + sum(interphrase),
    }


def stop_after_clause(speech, opened):
    rpc, js, store = opened
    prior = histories(store)
    native_offset = len(speech.records)
    worklet_offset, ack_offset = js("[window.fixtureWorklets.length,window.fixturePlayedAcks.length]")
    js("window.fixtureClauseCandidate=true;document.getElementById('text').value='Repeat that'")
    rpc(
        "Runtime.evaluate",
        expression="document.getElementById('send').click()",
        userGesture=True,
        returnByValue=True,
    )
    until(
        lambda: js(
            f"heard==={SPLIT}&&neuralStream!==null&&replyIsPlaying()&&"
            f"window.fixtureWorklets.length==={worklet_offset + 2}&&window.fixtureWorklets.at(-1).signal"
        ),
        seconds=45,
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
    until(lambda: len(speech.records) >= native_offset + 2, seconds=10)
    records = speech.records[native_offset:]
    assert [item["text"] for item in records] == segments("clause")
    acks = js("window.fixturePlayedAcks")[ack_offset:]
    worklets = js("window.fixtureWorklets")[worklet_offset:]
    assert acks == [{"heard": SPLIT, "complete": False}], acks
    assert worklets[0]["finished"] and worklets[-1]["stopPosted"] and worklets[-1]["disconnected"]
    assert worklets[-1]["finished"] is None
    assert histories(store) == prior and js(f"heard==={SPLIT}")
    return {
        "native": records,
        "worklets": worklets,
        "played_acks": acks,
        "exact_completed_prefix": SPLIT,
        "complete_ack": False,
        "unchanged_durable_turns": True,
    }


def run(args, output, stop):
    root = Path(__file__).resolve().parent.parent
    files = [
        Path(__file__).with_name("phrase_clause_candidate.js"),
        root / "prototype/imperium/pilot/voice_lab/voice.js",
        root / "prototype/imperium/pilot/voice_lab/speech-worklet.js",
    ]
    modes = MODES if args.mode == "both" else (args.mode,)
    report = {
        "complete": False,
        "spend": 0,
        "external_provider_calls": 0,
        "physical_listener": False,
        "voice": "pocket-alba",
        "literal": TEXT,
        "exact_split_offset": SPLIT,
        "rounds": args.rounds,
        "browser_requested": args.browser,
        "source_sha256": {path.name: sha256(path.read_bytes()).hexdigest() for path in files},
        "rows": [],
        "sidecars": {},
        "browser_stop": {},
        "warmups": {},
        "evidence": "actual local Pocket; optional actual muted browser fixture-only clause planner; no physical listener or runtime change",
    }
    retained = []

    def save(**values):
        report.update(values)
        (output / "partial-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    def add(mode, path, arm, round_number, result):
        row = {
            "mode": mode,
            "path": path,
            "arm": arm,
            "literal": "long",
            "round": round_number,
            "complete": True,
            **result,
        }
        report["rows"].append(row)
        save()
        print(
            json.dumps(
                {
                    "mode": mode,
                    "path": path,
                    "arm": arm,
                    "round": round_number,
                    "audio_ms": row["audio_ms"],
                    "requests": row["requests"],
                    "first_pcm_ms": row.get("first_pcm_ms"),
                    "native_wall_ms": row.get("total_producer_wall_ms"),
                    "interphrase_gap_ms": row.get("interphrase_gap_ms"),
                    "combined_gap_ms": row.get("combined_gap_ms"),
                    "event_metrics": {
                        k: row.get("event_metrics", {}).get(k)
                        for k in (
                            "stream_first_rendered_signal_ms",
                            "synthesis_request_to_end_event_ms",
                            "stream_underrun_ms",
                        )
                    },
                }
            ),
            flush=True,
        )
        return row

    assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE)
    assert "pocket-alba" in assets
    save()
    with patch("requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")) as outbound:
        for mode in modes:
            if stop.is_set():
                raise studio.StudioStopped
            closed = report["sidecars"][mode] = {"flags": ["--quantize"] if mode == "int8" else []}
            mode_output = output / mode
            mode_output.mkdir()
            try:
                with StockVoiceBank(assets) as bank, pocket.native(mode, stop, closed) as port:
                    speech = pocket.TimedPocket(port, bank)
                    speech.select_stock_voice("pocket-alba")
                    report["warmups"][mode] = pocket.direct(speech, "Ready.", stop)
                    save()
                    for round_number in range(1, args.rounds + 1):
                        for arm in ARMS if round_number % 2 else tuple(reversed(ARMS)):
                            pcm = bytearray() if args.vosk else None
                            row = add(mode, "direct", arm, round_number, direct_trial(speech, arm, stop, pcm))
                            if pcm is not None:
                                retained.append(({**row, "mode": f"{mode}/{arm}"}, pcm))
                    if args.browser:
                        with (
                            patch.object(pocket, "timing_instrument", timed_instrument),
                            pocket.browser_room(args.chrome, mode_output, speech) as opened,
                        ):
                            install_candidate(opened[1])
                            for arm in ARMS:
                                if stop.is_set():
                                    raise studio.StudioStopped
                                add(mode, "browser", arm, 1, browser_trial(speech, opened, arm))
                            report["browser_stop"][mode] = stop_after_clause(speech, opened)
                            save()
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
                save(mode_failed=mode, failure_type=type(exc).__name__)
                raise
        assert outbound.call_count == 0
    if args.vosk:
        try:
            save(local_word_error_screen=pocket.grade_synthetic(retained))
        finally:
            for _, pcm in retained:
                pcm.clear()
    save(complete=True)
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, choices=(1, 2), default=1)
    parser.add_argument("--mode", choices=("both", *MODES), default="both")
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
        lifetime = WindowsLifetime()
        guards.callback(lifetime.close)
        with stop_event() as stop:
            run(args, output, stop)


if __name__ == "__main__":
    main()

"""Explicit synthetic audio through real local ASR/voice WS; no owner/provider worker."""

import argparse
import json
import math
from pathlib import Path
import random
import secrets
import socket
import statistics
import struct
from tempfile import TemporaryDirectory
import threading
import time
import warnings
import wave
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab, OfflineRecognizer
from imperium.pilot.store import Store
from imperium.pilot.voice_capture import PROTOCOL, packet


def phone(pcm):
    # Fixture generation only: Python3.11's canonical oracle, not a production
    # dependency. A two-sample box average is not a complete carrier bandpass.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        import audioop
    values = struct.unpack("<" + "h" * (len(pcm) // 2), pcm)
    down = [round((values[i] + values[min(i + 1, len(values) - 1)]) / 2) for i in range(0, len(values), 2)]
    return audioop.lin2ulaw(struct.pack("<" + "h" * len(down), *down), 2)


def stats(values):
    return {
        "n": len(values),
        "median_ms": statistics.median(values),
        "p95_ms": sorted(values)[math.ceil(0.95 * len(values)) - 1],
    }


def wer(expected, actual):
    a, b = expected.lower().split(), actual.lower().split()
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            new.append(min(new[-1] + 1, row[j] + 1, row[j - 1] + (x != y)))
        row = new
    return row[-1] / max(1, len(a))


def run(model_path, audio, expected):
    from vosk import Model, SetLogLevel
    from websockets.sync.client import connect
    from websockets.sync.server import serve

    with wave.open(str(audio), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (
            1,
            2,
            16000,
        ) or not 0 < source.getnframes() <= 16000 * 20:
            raise ValueError("bounded-synthetic-mono16k-WAV-required")
        pcm = source.readframes(source.getnframes())
    rng = random.Random(42)
    values = struct.unpack("<" + "h" * (len(pcm) // 2), pcm)
    noisy = struct.pack(
        "<" + "h" * len(values),
        *[max(-32767, min(32767, round(v * 0.65) + rng.randint(-1400, 1400))) for v in values],
    )
    phone_data = phone(pcm)
    cases = [
        ("clean", "pcm16", pcm, None),
        ("mulaw8", "mulaw8", phone_data, None),
        ("phone-jitter", "mulaw8", phone_data, "jitter"),
        ("noisy", "pcm16", noisy, None),
        ("clipped-start", "pcm16", pcm[3200:], None),
        ("in-sentence-silence", "pcm16", pcm[:35200] + bytes(22400) + pcm[35200:], None),
        ("phone-gap", "mulaw8", phone_data, "gap"),
        ("phone-out-of-order", "mulaw8", phone_data, "order"),
    ]
    SetLogLevel(-1)
    model = Model(str(model_path))
    reports = []
    for name, format, data, fault in cases:
        with TemporaryDirectory(prefix="vance-stream-fault-") as directory:
            asr_frames, asr_flush = [], []

            class MeasuredRecognizer(OfflineRecognizer):
                def feed(self, pcm):
                    started = time.perf_counter()
                    try:
                        return super().feed(pcm)
                    finally:
                        asr_frames.append((time.perf_counter() - started) * 1000)

                def flush(self):
                    started = time.perf_counter()
                    try:
                        return super().flush()
                    finally:
                        asr_flush.append((time.perf_counter() - started) * 1000)

            store = Store(Path(directory) / "pilot.sqlite3")
            store.register("fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("fixture", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture'")
            pilot = Pilot(store, reasoner=None, sms_adapter=None, daily_model_calls=0)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            lab = BrowserVoiceLab(pilot, "fixture", port=port, lifetime=45, model=model)
            with (
                patch("imperium.pilot.local_voice.OfflineRecognizer", MeasuredRecognizer),
                serve(
                    lab.handle,
                    "127.0.0.1",
                    port,
                    process_request=lab.request,
                    max_size=16384,
                    max_queue=8,
                    close_timeout=0.2,
                ) as server,
            ):
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                events = []
                processing = []
                try:
                    with connect(
                        f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None, close_timeout=0.2
                    ) as ws:

                        def send(v):
                            ws.send(json.dumps(v))

                        def until(kind, final=None):
                            for _ in range(200):
                                v = json.loads(ws.recv(timeout=5))
                                events.append(v)
                                if v["type"] == kind and (final is None or v.get("final") == final):
                                    return v
                            raise ValueError("missing-probe-event")

                        send({"token": lab.token})
                        assert until("ready")["capture_protocol"] == PROTOCOL
                        capture = secrets.token_hex(12)
                        send({"type": "mic-start", "auto": False, "capture": capture, "format": format})
                        chunk = 3200 if format == "pcm16" else 160
                        rate = 32000 if format == "pcm16" else 8000
                        packets = [
                            (i, start, data[start : start + chunk])
                            for i, start in enumerate(range(0, len(data), chunk))
                        ]
                        if fault == "gap":
                            packets.pop(8)
                        if fault == "order":
                            packets[8], packets[9] = packets[9], packets[8]
                        began = time.monotonic()
                        for i, start, body in packets:
                            wait = (
                                began
                                + start / rate
                                + (0.004 * (i % 5) if fault == "jitter" else 0)
                                - time.monotonic()
                            )
                            if wait > 0:
                                time.sleep(wait)
                            before = time.perf_counter()
                            ws.send(
                                packet(
                                    capture,
                                    i,
                                    start // 2 if format == "pcm16" else start,
                                    body,
                                    final=start + len(body) == len(data),
                                )
                            )
                            processing.append((time.perf_counter() - before) * 1000)
                            if fault in {"gap", "order"} and i >= 10:
                                break
                        send({"type": "mic-finish", "capture": capture})
                        if fault in {"gap", "order"}:
                            result = until("capture-error")
                            transcript = None
                            assert result["code"] == "capture-media-gap"
                        else:
                            result = until("transcript", True)
                            transcript = result["text"]
                        assert store.history("fixture") == []
                        send({"type": "text", "text": "hello"})
                        reply = until("reply")
                        assert reply["action_id"] is None
                        prefix = min(5, len(reply["text"]))
                        send(
                            {
                                "type": "played",
                                "generation": reply["generation"],
                                "heard": prefix,
                                "complete": False,
                            }
                        )
                        send({"type": "interrupt", "generation": reply["generation"], "heard": prefix})
                        assert until("interrupted")["external_work_cancelled"] is False
                        send(
                            {
                                "type": "played",
                                "generation": reply["generation"],
                                "heard": len(reply["text"]),
                                "complete": True,
                            }
                        )
                        # A subsequent command is a barrier proving the late ack was processed.
                        send({"type": "voice-select", "voice_id": "synthetic-local", "language": "en-US"})
                        until("voice-selected")
                        with store.db() as db:
                            assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                            assert db.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == 0
                        assert [
                            m["content"] for m in store.history("fixture") if m["role"] == "assistant"
                        ] == [reply["text"][:prefix]]
                        reports.append(
                            {
                                "case": name,
                                "format": format,
                                "fault": fault,
                                "transcript": transcript,
                                "word_error_rate": wer(expected, transcript)
                                if transcript is not None
                                else None,
                                "capture_error": result.get("code"),
                                "frames_attempted": len(processing),
                                "capture": lab.capture_stats,
                                "client_frame_send": stats(processing),
                                "asr_frame_processing": stats(asr_frames) if asr_frames else None,
                                "asr_final_processing": stats(asr_flush) if asr_flush else None,
                                "tasks": 0,
                                "model_usage_rows": 0,
                                "heard_prefix_verified": True,
                                "late_ack_ignored": True,
                                "evidence": "actual loopback WS, real Vosk, synthetic replay; typed deterministic fallback; no speech playback",
                            }
                        )
                finally:
                    server.shutdown()
                    thread.join(3)
                    assert lab.idle.wait(3)
        print("Completed synthetic streaming case:", name, flush=True)
    return {
        "evidence": "synthetic media through actual authenticated local streaming/ASR/shared history",
        "carrier_connection": False,
        "human_listening": False,
        "live_provider_calls": 0,
        "new_model_inference": 0,
        "spend": "$0",
        "expected_synthetic_text": expected,
        "cases": reports,
        "limits": [
            "manual transcript review only",
            "client send timings are not ASR/first-audio latency",
            "no acoustic or phone acceptance",
            "two-sample box average is not full carrier filtering",
        ],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asr-model", type=Path, required=True)
    p.add_argument("--synthetic-audio", type=Path, required=True)
    p.add_argument("--expected-text", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        p.error("Use a new evidence output path")
    result = run(args.asr_model, args.synthetic_audio, args.expected_text)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
    print("Saved synthetic streaming evidence; live provider/model calls and spend0.")

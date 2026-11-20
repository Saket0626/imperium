"""Replay explicitly synthetic, hashed PCM through real local ASR/watch WebSocket.

No account worker, connector, model inference, speech playback or live audio.
The injected reply is a fixture for echo comparison, never a model success claim.
"""

import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import secrets
import socket
import statistics
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab, OfflineRecognizer
from imperium.pilot.store import Store
from imperium.pilot.voice_capture import packet
from imperium.pilot.voice_interruption import VERSION


REPLY = "We can talk for a while, or leave a little quiet. You can stop whenever you like."


def load_cases(path):
    if path.stat().st_size > 5_000_000:
        raise ValueError("synthetic-manifest-too-large")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest["sample_rate"] != 16000 or "synthetic" not in manifest["evidence"]:
        raise ValueError("explicit-synthetic-mono16k-required")
    rows = []
    for row in manifest["cases"]:
        data = base64.b64decode(row["pcm_s16le_base64"], validate=True)
        if not 2 <= len(data) <= 32000 * 12 or len(data) % 2:
            raise ValueError("synthetic-media-bounds")
        if row["samples"] != len(data) // 2 or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("synthetic-media-hash")
        rows.append(({k: v for k, v in row.items() if k != "pcm_s16le_base64"}, data))
    if len(rows) != 7:
        raise ValueError("seven-preserved-baseline-cases-required")
    quiet = next(data for row, data in rows if row["case"] == "quiet")
    echo = next(data for row, data in rows if row["case"] == "injected-assistant-echo")
    # Deliberate counterexamples: the same waveform cannot establish who spoke,
    # and echo rejection cannot distinguish a user repeating those exact words.
    for name, data, expected in (
        ("second-speaker-identical-waveform", quiet, False),
        ("user-repeats-reply-identical-waveform", echo, True),
        ("one-sample-tail", quiet + bytes(2), True),
    ):
        rows.append(
            (
                {
                    "case": name,
                    "expected_interrupt": expected,
                    "samples": len(data) // 2,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "diagnostic": True,
                },
                data,
            )
        )
    return rows


def stats(values):
    return {
        "n": len(values),
        "median_ms": statistics.median(values),
        "p95_ms": sorted(values)[max(0, math.ceil(0.95 * len(values)) - 1)],
    }


def run(model_path, manifest_path, *, phone_only=False, activity_factory=None):
    from vosk import Model, SetLogLevel
    from websockets.sync.client import connect
    from websockets.sync.server import serve

    cases = load_cases(manifest_path)
    if phone_only:
        from probe_voice_faults import phone

        selected = {"quiet", "correction", "backchannel", "injected-assistant-echo"}
        cases = [
            ({**row, "case": "phone-" + row["case"], "format": "mulaw8"}, phone(data))
            for row, data in cases
            if row["case"] in selected
        ]
    SetLogLevel(-1)
    model = Model(str(model_path))
    reports = []
    for row, data in cases:
        format = row.get("format", "pcm16")
        chunk, rate = (160, 8000) if format == "mulaw8" else (3200, 32000)
        frame_times = []

        class MeasuredRecognizer(OfflineRecognizer):
            def feed(self, pcm):
                before = time.perf_counter()
                try:
                    return super().feed(pcm)
                finally:
                    frame_times.append((time.perf_counter() - before) * 1000)

        with TemporaryDirectory(prefix="vance-watch-fixture-") as directory:
            store = Store(Path(directory) / "pilot.sqlite3")
            store.register("fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("fixture", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture'")
            pilot = Pilot(store, reasoner=None, sms_adapter=None, daily_model_calls=0)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            lab = BrowserVoiceLab(
                pilot, "fixture", port=port, lifetime=45, model=model, activity_factory=activity_factory
            )
            with (
                patch("imperium.pilot.local_voice.OfflineRecognizer", MeasuredRecognizer),
                patch("imperium.pilot.local_voice.respond", return_value=(REPLY, None)),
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
                events, confirmed = [], None
                capture_started = None
                try:
                    with connect(
                        f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None, close_timeout=0.2
                    ) as ws:

                        def send(value):
                            ws.send(json.dumps(value))

                        def until(kind):
                            for _ in range(200):
                                event = json.loads(ws.recv(timeout=5))
                                if event["type"] == "speech-activity" and capture_started is not None:
                                    event["client_received_since_first_packet_ms"] = (
                                        time.monotonic() - capture_started
                                    ) * 1000
                                events.append(event)
                                if event["type"] == "capture-error":
                                    raise ValueError("synthetic-capture-failed:" + event["code"])
                                if event["type"] == kind:
                                    return event
                            raise ValueError("missing-probe-event")

                        def barrier():
                            send({"type": "voice-select", "voice_id": "fixture-local", "language": "en-US"})
                            until("voice-selected")

                        send({"token": lab.token})
                        ready = until("ready")
                        assert ready["interruption_protocol"] == VERSION
                        recognition = ready["recognition"]
                        if recognition["state"] == "preparing":
                            recognition = until("recognition-state")
                        if recognition["state"] != "ready":
                            raise ValueError("synthetic-recognition-unavailable")
                        send({"type": "text", "text": "Synthetic reply fixture"})
                        reply = until("reply")
                        assert reply["text"] == REPLY and reply["action_id"] is None
                        capture = secrets.token_hex(12)
                        send(
                            {
                                "type": "mic-start",
                                "capture": capture,
                                "format": format,
                                "auto": False,
                                "watch": True,
                                "generation": reply["generation"],
                            }
                        )
                        began = time.monotonic()
                        capture_started = began
                        stopped = False
                        for sequence, start in enumerate(range(0, len(data), chunk)):
                            body = data[start : start + chunk]
                            delay = began + start / rate - time.monotonic()
                            if delay > 0:
                                time.sleep(delay)
                            ws.send(
                                packet(
                                    capture,
                                    sequence,
                                    start if format == "mulaw8" else start // 2,
                                    body,
                                    final=start + len(body) == len(data),
                                )
                            )
                            barrier()
                            found = next((e for e in events if e["type"] == "speech-confirmed"), None)
                            if found and not stopped:
                                confirmed = found
                                send(
                                    {
                                        "type": "interrupt",
                                        "capture": capture,
                                        "generation": reply["generation"],
                                        "heard": 5,
                                    }
                                )
                                assert until("interrupted")["external_work_cancelled"] is False
                                stopped = True
                        send({"type": "mic-finish", "capture": capture})
                        transcript = None
                        if stopped:
                            while True:
                                final = until("transcript")
                                if final["final"]:
                                    transcript = final["text"]
                                    break
                        else:
                            until("watch-ended")
                            send({"type": "interrupt", "generation": reply["generation"], "heard": 5})
                            until("interrupted")
                        send(
                            {
                                "type": "played",
                                "generation": reply["generation"],
                                "heard": len(REPLY),
                                "complete": True,
                            }
                        )
                        barrier()
                        history = store.history("fixture")
                        assert [m["content"] for m in history if m["role"] == "assistant"] == [REPLY[:5]]
                        assert sum(m["role"] == "user" for m in history) == 1
                        with store.db() as db:
                            assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                            assert db.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == 0
                        if lab.activity is not None:
                            lab.activity.close(timeout=0.5)
                        reports.append(
                            {
                                **row,
                                "format": format,
                                "wire_sha256": hashlib.sha256(data).hexdigest(),
                                "interrupted": stopped,
                                "matches_fixture_intent": stopped == row["expected_interrupt"],
                                "source_start_to_recognition_ms": confirmed["source_samples"] / 16
                                if confirmed
                                else None,
                                "review_required": confirmed["review_required"] if confirmed else None,
                                "asr_frame_processing": stats(frame_times),
                                "transcript": transcript,
                                "heard_prefix_verified": True,
                                "late_ack_ignored": True,
                                "tasks": 0,
                                "model_usage_rows": 0,
                                "local_activity": lab.activity.snapshot() if lab.activity else None,
                                "activity_events": [e for e in events if e["type"] == "speech-activity"],
                            }
                        )
                finally:
                    server.shutdown()
                    thread.join(3)
                    assert lab.idle.wait(3)
        print("Completed recognition/watch fixture:", row["case"], flush=True)
    return {
        "evidence": "real Vosk + actual authenticated loopback WebSocket; same hashed synthetic PCM as RMS baseline",
        "protocol": VERSION,
        "cases": reports,
        "automatic_interruption_accepted": False,
        "spend": "$0",
        "new_model_inference": sum(r["local_activity"]["windows"] for r in reports if r["local_activity"]),
        "new_language_model_inference": 0,
        "activity_mode": "shadow" if activity_factory else "off",
        "live_provider_calls": 0,
        "human_listening": False,
        "carrier_connection": False,
        "limits": [
            "source-to-recognition is not acoustic playback-stop latency",
            "fixture reply, no synthesis or real model response to audio",
            "no speaker identity or echo cancellation claim",
            "repeated reply and second-speaker labels are deliberate identical-waveform counterexamples",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asr-model", type=Path, required=True)
    parser.add_argument("--synthetic-waveforms", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--phone-only", action="store_true", help="Four phone-transformed baseline cases only"
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh evidence output path")
    result = run(args.asr_model, args.synthetic_waveforms, phone_only=args.phone_only)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
    print("Saved recognition interruption evidence, including counterexamples; no acceptance claim.")

"""Bounded synthetic fixture server for the browser-source/real-ASR turn probe.

Loopback only, temporary account/database, no provider worker or external executor.
Private ready token/media/report files must remain outside Git.
"""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import random
import secrets
import socket
import struct
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
import wave
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from imperium.pilot.voice_activity import SileroActivity

DELAYED_REPLY_SECONDS = 3.5


def read_wav(path, samples=None):
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 16000):
            raise ValueError("synthetic-mono16k-required")
        return source.readframes(samples or source.getnframes())


def fixtures(bundle, clean):
    key = json.loads((bundle / "private-key.json").read_text())
    if "synthetic" not in key["evidence"]:
        raise ValueError("explicit-synthetic-bundle-required")

    def clip(name):
        row = next(r for r in key["clips"] if r["case"] == name and r["condition"] == "analysis-off")
        data = read_wav(bundle / "media" / (row["id"] + ".wav"), row["input_samples"])
        if hashlib.sha256(data).hexdigest() != row["input_sha256"]:
            raise ValueError("synthetic-source-hash")
        return data

    hesitation = clip("hesitation")
    samples = struct.unpack("<" + "h" * (len(hesitation) // 2), hesitation)
    runs = []
    start = None
    for i, value in enumerate(samples):
        if value == 0 and start is None:
            start = i
        elif value != 0 and start is not None:
            if start > 0 and i - start >= 6400:
                runs.append((start, i))
            start = None
    if not runs:
        raise ValueError("authored-internal-silence-not-found")
    start, end = max(runs, key=lambda r: r[1] - r[0])
    long_pause = hesitation[: start * 2] + bytes(22400 * 2) + hesitation[end * 2 :]
    clean_data = read_wav(clean)
    rng = random.Random(42)
    keyboard = bytearray(32000)
    for offset in range(0, 16000, 3200):
        for i in range(offset, offset + 80):
            struct.pack_into("<h", keyboard, i * 2, rng.randint(-6000, 6000))
    rows = []
    for name, data, annotation in (
        ("clean", clean_data, clean_data),
        ("quiet", clip("quiet"), clip("quiet")),
        ("hesitation", hesitation, hesitation),
        ("pause1400", long_pause, long_pause),
        ("keyboard-after-speech", clean_data + bytes(keyboard), clean_data),
    ):
        values = struct.unpack("<" + "h" * (len(annotation) // 2), annotation)
        last = max(i for i, v in enumerate(values) if abs(v) > 5) + 1
        rows.append(
            {
                "case": name,
                "samples": len(data) // 2,
                "last_speech_sample": last,
                "sha256": hashlib.sha256(data).hexdigest(),
                "pcm_s16le_base64": base64.b64encode(data).decode(),
            }
        )
    return {
        "evidence": "approved synthetic Windows TTS + controlled internal gap/keyboard impulses; no human audio",
        "sample_rate": 16000,
        "cases": rows,
        "pause1400_original_gap_samples": end - start,
    }


def verified_fixture_state(store, audio_sessions, account_id="fixture"):
    history = store.history(account_id, limit=100)
    with store.db() as db:
        messages = db.execute("SELECT COUNT(*) FROM messages WHERE account_id=?", (account_id,)).fetchone()[0]
        tasks = db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        usage = db.execute("SELECT COUNT(*) FROM usage").fetchone()[0]
    assert len(history) == messages, "fixture-history-export-incomplete"
    assistant = [m["content"] for m in history if m["role"] == "assistant"]
    assert len(assistant) == audio_sessions and all(text == "A " for text in assistant), (
        "fixture-heard-prefix-mismatch"
    )
    assert tasks == usage == 0
    return history, messages, tasks, usage


def serve_probe(args):
    from vosk import Model, SetLogLevel
    from websockets.sync.server import serve

    directory = args.private_directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    dataset = fixtures(args.synthetic_bundle, args.synthetic_clean)
    (directory / "cases.json").write_text(json.dumps(dataset), encoding="utf-8")
    baseline = subprocess.check_output(
        ["git", "show", args.baseline + ":prototype/imperium/pilot/voice_lab/voice.js"]
    )
    (directory / "baseline-voice.js").write_bytes(baseline)
    SetLogLevel(-1)
    model = Model(str(args.asr_model))
    activity = SileroActivity(args.activity_model) if args.activity_model else None
    token = secrets.token_urlsafe(32)
    records = []
    slot = threading.Lock()
    with TemporaryDirectory(prefix="vance-turn-fixture-") as temp:
        store = Store(Path(temp) / "pilot.sqlite3")
        store.register("fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("fixture", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture'")
        pilot = Pilot(store, reasoner=None, sms_adapter=None, daily_model_calls=0)
        with socket.socket() as bound:
            bound.bind(("127.0.0.1", 0))
            port = bound.getsockname()[1]
        template = BrowserVoiceLab(pilot, "fixture", port=port, lifetime=args.seconds, model=model)

        def respond(pilot, account, text, *rest, **kwargs):
            if text == "Fixture delayed reply":
                # An idle lab without an activity detector polls once per second.
                time.sleep(DELAYED_REPLY_SECONDS)
            return "A fixture response. This is not a provider result.", None

        def handler(connection):
            if not slot.acquire(blocking=False):
                connection.close(1008, "Fixture busy")
                return
            lab = BrowserVoiceLab(
                pilot,
                "fixture",
                port=port,
                lifetime=args.seconds,
                model=model,
                activity_factory=activity.stream if activity else None,
            )
            lab.token = token
            try:
                lab.handle(connection)
            finally:
                assert lab.idle.wait(3)
                records.append(
                    {
                        "endpoint": lab.endpoint_stats,
                        "activity": lab.activity_stats,
                        "capture": lab.capture_stats,
                    }
                )
                slot.release()

        with (
            patch("imperium.pilot.local_voice.respond", side_effect=respond),
            serve(
                handler,
                "127.0.0.1",
                port,
                process_request=template.request,
                max_size=16384,
                max_queue=8,
                close_timeout=0.2,
            ) as server,
        ):
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            ready = {
                "url": f"ws://127.0.0.1:{port}/session",
                "origin": template.origin,
                "token": token,
                "baseline": args.baseline,
                "fixture_reply_delay_ms": int(DELAYED_REPLY_SECONDS * 1000),
                "baseline_sha256": hashlib.sha256(baseline).hexdigest(),
                "evidence": "synthetic fixture only; no owner/provider account",
                "source_root": str(Path.cwd()),
                "source_sha256": {
                    name: hashlib.sha256(Path(name).read_bytes()).hexdigest()
                    for name in (
                        "prototype/imperium/pilot/voice_endpoint.py",
                        "prototype/imperium/pilot/local_voice.py",
                        "prototype/imperium/pilot/voice_lab/voice.js",
                        "ops/probe_voice_turns.mjs",
                    )
                },
            }
            (directory / "ready.json").write_text(json.dumps(ready), encoding="utf-8")
            print("Synthetic loopback turn fixture ready; private token saved without printing.", flush=True)
            deadline = time.monotonic() + args.seconds
            try:
                while time.monotonic() < deadline and not (directory / "stop").exists():
                    time.sleep(0.05)
            finally:
                server.shutdown()
                thread.join(3)
        history, messages, tasks, usage = verified_fixture_state(
            store, sum(r["capture"] is not None for r in records)
        )
        result = {
            "evidence": "actual authenticated loopback WS/Vosk with temporary fixture Store; client source VM and simulated playback acknowledgements",
            "sessions": records,
            "history": history,
            "verified_message_rows": messages,
            "all_fixture_prefixes_verified": True,
            "tasks": tasks,
            "language_model_usage_rows": usage,
            "external_provider_calls": 0,
            "language_model_inference": 0,
            "spend": "$0",
            "human_listening": False,
            "carrier_connection": False,
            "actual_owner_account": False,
            "source_sha256": ready["source_sha256"],
        }
        (directory / "server-report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("Synthetic loopback turn fixture stopped; zero external tasks/usage.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-directory", type=Path, required=True)
    parser.add_argument("--synthetic-bundle", type=Path, required=True)
    parser.add_argument("--synthetic-clean", type=Path, required=True)
    parser.add_argument("--asr-model", type=Path, required=True)
    parser.add_argument("--activity-model", type=Path)
    parser.add_argument("--baseline", default="c415047")
    parser.add_argument("--seconds", type=int, default=240)
    args = parser.parse_args()
    if not 10 <= args.seconds <= 600:
        parser.error("Use a bounded10–600-second fixture run")
    serve_probe(args)

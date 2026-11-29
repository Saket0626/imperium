"""One actual pinned Pocket correction after deliberately held reader retirement.

Measures adapter continuity, not natural cancellation frequency, acoustic
hearing or native latency improvement. No actual user input or stored PCM.
"""

import argparse
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import threading
import time
from unittest.mock import patch
import wave

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_speech import PocketSpeech, RETIRED_READER_GRACE
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.supervision import RuntimeLock
import probe_pocket_smoothness as prior
import run_shared_voice_studio as studio
from imperium.pilot.studio_warm_model import warm_host_active


OLD = prior.LITERALS["long"]
NEW = "The copper telescope mount is sturdy."


def pins():
    files = (
        Path(__file__),
        Path(prior.__file__),
        Path(studio.__file__),
        studio.SOURCE / "imperium/pilot/local_speech.py",
        studio.SOURCE / "imperium/pilot/pocket_voice_catalog.py",
    )
    return {path.name: sha256(path.read_bytes()).hexdigest() for path in files}


def run(output, stop):
    before = pins()
    report = {
        "complete": False,
        "spend": 0,
        "external_provider_calls": 0,
        "physical_listener": False,
        "pcm_stored": False,
        "source_sha256": before,
        "speech": "pinned-default-float32",
        "voice": "pocket-alba",
        "grace_ms": RETIRED_READER_GRACE * 1000,
        "controlled_release_delay_ms": 50,
        "native_close": {},
    }
    entered, release = threading.Event(), threading.Event()
    request_texts = []
    bank_port = None

    class HeldRetirement(PocketSpeech):
        def _read_pcm(self, text, **kwargs):
            request_texts.append(text)
            try:
                yield from super()._read_pcm(text, **kwargs)
            finally:
                if text == OLD:
                    # The original actual local transport ended. Deliberately
                    # hold only the owned Python reader's terminal cleanup.
                    entered.set()
                    if not release.wait(3):
                        raise RuntimeError("probe-retirement-timeout")

    try:
        assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE, current=lambda: not stop.is_set())
        assert "pocket-alba" in assets
        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
            ) as outbound,
            StockVoiceBank(assets) as bank,
            prior.native("float32-default", stop, report["native_close"]) as port,
        ):
            bank_port = bank._server.server_port
            renderer = HeldRetirement(port, stock_bank=bank)
            renderer.select_stock_voice("pocket-alba")
            started = time.perf_counter()
            old = renderer.stream(OLD, current=lambda: not stop.is_set())
            try:
                first = next(old)
                report["old_first_pcm_ms"] = (time.perf_counter() - started) * 1000
                report["old_consumed_samples"] = len(first) // 2
                cancel_started = time.perf_counter()
                old.close()
                report["retired_consumer_return_ms"] = (time.perf_counter() - cancel_started) * 1000
                assert entered.wait(2) and not release.is_set()
                assert renderer._reader_slot.locked()
                released_at = []

                def release_old():
                    released_at.append(time.perf_counter())
                    release.set()

                timer = threading.Timer(0.05, release_old)
                timer.start()
                try:
                    started = time.perf_counter()
                    first_new_ms = None
                    pcm = bytearray()
                    for frame in renderer.stream(NEW, current=lambda: not stop.is_set()):
                        assert len(frame) and len(frame) % 2 == 0 and len(frame) <= 4096
                        if first_new_ms is None:
                            first_new_ms = (time.perf_counter() - started) * 1000
                        pcm.extend(frame)
                    report["new_first_pcm_ms"] = first_new_ms
                    report["new_complete_ms"] = (time.perf_counter() - started) * 1000
                    report["held_reader_release_ms"] = (released_at[0] - started) * 1000
                    result = renderer._closed_wav(pcm)
                    with wave.open(BytesIO(result), "rb") as audio:
                        report["new_samples"] = audio.getnframes()
                        report["new_exact_wav_pcm"] = audio.readframes(audio.getnframes()) == pcm
                        report["new_format"] = [
                            audio.getframerate(),
                            audio.getnchannels(),
                            audio.getsampwidth(),
                        ]
                    report["new_peak"] = max(abs(item[0]) for item in struct.iter_unpack("<h", pcm))
                    assert (
                        report["new_exact_wav_pcm"]
                        and report["new_format"] == [24000, 1, 2]
                        and report["new_peak"] > 300
                        and request_texts == [OLD, NEW]
                        and len(pcm) <= 960000
                    )
                    pcm.clear()
                    del result
                finally:
                    release.set()
                    timer.join()
            finally:
                release.set()
                old.close()
                assert renderer._reader_slot.acquire(timeout=2)
                renderer._reader_slot.release()
            report["actual_exact_adapter_read_count"] = len(request_texts)
            report["bank_asset_requests"] = bank.served_counts()
            report["blocked_outbound_attempts"] = outbound.call_count
        report["bank_closed"] = studio.socket_closed(bank_port)
        report["complete"] = True
    except Exception as error:
        report["failure_type"] = type(error).__name__
        raise
    finally:
        release.set()
        report["source_unchanged"] = before == pins()
        report["complete"] = bool(
            report["complete"]
            and report["source_unchanged"]
            and report["bank_closed"]
            and report["native_close"].get("port_closed")
            and report["native_close"].get("child_exited")
            and report["blocked_outbound_attempts"] == 0
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2), flush=True)
    return report["complete"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = studio.private_file(args.output)
    output.mkdir()
    with ExitStack() as guards:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        lifetime = WindowsLifetime()
        guards.callback(lifetime.close)
        with stop_event() as stop:
            return 0 if run(output, stop) else 1


if __name__ == "__main__":
    raise SystemExit(main())

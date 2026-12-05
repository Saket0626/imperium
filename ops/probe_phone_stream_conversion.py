"""Measure a real pinned local render's earliest phone packet vs full buffer.

No carrier connection or audio playback. All phrases are fixed synthetic data;
only hashes, counts and local timing are retained. Each comparison uses the
same native synthesis and exact baseline codec, not different random voices.
"""

from __future__ import annotations

import argparse
import audioop
import hashlib
import json
from pathlib import Path
import statistics
import threading
import time

from imperium.pilot.local_speech import PocketSpeech, LocalSpeechError
from imperium.pilot.model_runtime import WindowsLifetime
import run_shared_voice_studio as studio


PHRASES = {
    "clock": "It's twelve o'clock in the afternoon.",
    "calendar": "You're free on Thursday at noon and two thirty. Would you like for me to offer Joe both?",
    "work": "I have the calendar result. Review the two windows before I prepare the message.",
    "company": "That sounds like a long day. We can take a moment, or talk through what happened, whenever you're ready.",
}


class ObservedSpeech(PocketSpeech):
    def reset(self):
        self.raw = bytearray()
        self.source_complete = None
        self.first_pcm = None
        self.start = time.perf_counter()

    def stream(self, text, *, current, _preview_voice=None):
        for chunk in super().stream(text, current=current, _preview_voice=_preview_voice):
            if self.first_pcm is None:
                self.first_pcm = self.elapsed()
            self.raw.extend(chunk)
            yield chunk
        self.source_complete = self.elapsed()

    def elapsed(self):
        return (time.perf_counter() - self.start) * 1000


def sample(renderer, name, text, repetition):
    renderer.reset()
    packets = []
    first = first_signal = None
    for packet in renderer.phone_chunks(text, current=lambda: True):
        arrival = renderer.elapsed()
        if first is None:
            first = arrival
        if first_signal is None and audioop.max(audioop.ulaw2lin(packet, 2), 2) >= 300:
            first_signal = arrival
        packets.append(packet)
    complete = renderer.elapsed()
    raw = bytes(renderer.raw)
    baseline = audioop.lin2ulaw(audioop.ratecv(raw, 2, 1, 24000, 8000, None)[0], 2)
    result = b"".join(packets)
    assert baseline == result and renderer.source_complete is not None and first_signal is not None
    assert packets and all(len(p) == 320 for p in packets[:-1]) and 1 <= len(packets[-1]) <= 320
    return {
        "fixture": name,
        "repeat": repetition,
        "first_pcm_ms": round(renderer.first_pcm, 3),
        "first_packet_ms": round(first, 3),
        "first_signal_packet_ms": round(first_signal, 3),
        "full_source_available_ms": round(renderer.source_complete, 3),
        "complete_ms": round(complete, 3),
        "packet_count": len(packets),
        "source_samples": len(raw) // 2,
        "phone_samples": len(result),
        "byte_match": True,
        "phone_sha256": hashlib.sha256(result).hexdigest(),
    }


def run(output):
    output = output.resolve()
    if not output.is_relative_to(studio.PRIVATE.resolve()):
        raise ValueError("private-output-required")
    output.mkdir(parents=True, exist_ok=False)
    stop = threading.Event()
    report = {
        "complete": False,
        "evidence": "actual isolated local Pocket TTS and streaming codec, no carrier or playback",
        "spend": 0,
        "rows": [],
        "real_audio": False,
        "actual_provider_calls": 0,
    }
    child = lifetime = None
    port = studio.ports(1)[0]
    try:
        studio.validate_pocket(stop)
        lifetime = WindowsLifetime()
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
            ],
            studio.isolated_environment(),
        )
        studio.wait_until(lambda: studio.pocket_health(port), [child], stop, 45, "local-speech-not-ready")
        renderer = ObservedSpeech(port)
        sample(renderer, "warmup", "Ready.", 0)
        for repeat in range(1, 4):
            for name, phrase in PHRASES.items():
                report["rows"].append(sample(renderer, name, phrase, repeat))
        renderer.reset()
        current = threading.Event()
        current.set()
        stream = renderer.phone_chunks(PHRASES["company"], current=current.is_set)
        assert len(next(stream)) == 320
        stopped = time.perf_counter()
        current.clear()
        try:
            next(stream)
        except LocalSpeechError as exc:
            assert str(exc) == "stale-local-speech"
        else:
            raise AssertionError("retired packet yielded")
        finally:
            stream.close()
        report["cancel_to_exit_ms"] = round((time.perf_counter() - stopped) * 1000, 3)
        report["replacement"] = sample(renderer, "replacement", "Ready.", 1)
        rows = report["rows"]
        report["summary"] = {
            "n": len(rows),
            **{
                f"median_{key}": round(statistics.median(row[key] for row in rows), 3)
                for key in (
                    "first_packet_ms",
                    "first_signal_packet_ms",
                    "full_source_available_ms",
                    "complete_ms",
                )
            },
        }
        report["summary"]["median_head_start_ms"] = round(
            statistics.median(
                row["full_source_available_ms"] - row["first_signal_packet_ms"] for row in rows
            ),
            3,
        )
        report["complete"] = len(rows) == 12 and all(row["byte_match"] for row in rows)
    finally:
        studio.stop_process(child)
        if lifetime is not None:
            lifetime.close()
        report["cleanup"] = studio.confirm_port_cleanup({"speech": port if child is not None else None})
        report["owned_child_reaped"] = child is None or child.poll() is not None
        report["complete"] = (
            report["complete"] and report["cleanup"]["closed"] and report["owned_child_reaped"]
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]
    print(
        json.dumps(
            {"summary": report["summary"], "cancel_to_exit_ms": report["cancel_to_exit_ms"], "complete": True}
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)

"""Opt-in loopback lab probe using a synthetic WAV; never records human audio."""

import argparse
import json
import math
from pathlib import Path
import statistics
import secrets
import time
from urllib.parse import urlsplit
import wave

from websockets.sync.client import connect
from imperium.pilot.profiles import preview_profile
from imperium.pilot.voice_capture import packet, PROTOCOL


def summary(values):
    return {
        "n": len(values),
        "median_ms": statistics.median(values),
        "p95_ms": sorted(values)[math.ceil(len(values) * 0.95) - 1],
    }


def probe(url_file, audio, runs):
    parsed = urlsplit(Path(url_file).read_text(encoding="utf-8").strip())
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.fragment:
        raise ValueError("explicit-loopback-lab-required")
    origin = f"http://127.0.0.1:{parsed.port}"
    with wave.open(str(audio), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 16000):
            raise ValueError("synthetic-wav-must-be-mono-s16-16k")
        if not 0 < source.getnframes() <= 16000 * 20:
            raise ValueError("synthetic-clip-too-long")
        frames = []
        while data := source.readframes(1600):
            frames.append(data)
    events = []
    cadence_events = []

    def send(ws, value):
        ws.send(json.dumps(value))

    with connect(
        f"ws://127.0.0.1:{parsed.port}/session", origin=origin, proxy=None, max_size=16384, close_timeout=1
    ) as ws:
        send(ws, {"token": parsed.fragment})
        ready = json.loads(ws.recv(timeout=3))
        if (
            ready.get("type") != "ready"
            or ready.get("external_execution") is not False
            or ready.get("capture_protocol") != PROTOCOL
        ):
            raise ValueError("offline-proposal-only-lab-required")
        readiness = ready.get("recognition", {}).get("state")
        deadline = time.perf_counter() + 10
        while readiness == "preparing":
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                raise ValueError("lab-recognition-preparation-timeout")
            event = json.loads(ws.recv(timeout=remaining))
            if event.get("type") == "recognition-state":
                readiness = event.get("state")
        if readiness != "ready":
            raise ValueError("lab-recognition-unavailable")
        capture = secrets.token_hex(12)
        send(ws, {"type": "mic-start", "auto": False, "capture": capture, "format": "pcm16"})
        started = time.perf_counter()
        for index, frame in enumerate(frames):
            remaining = started + (index * 1600 + len(frame) // 2) / 16000 - time.perf_counter()
            if remaining > 0:
                time.sleep(remaining)
            ws.send(packet(capture, index, index * 1600, frame, final=index == len(frames) - 1))
        finished = time.perf_counter()
        send(ws, {"type": "mic-finish", "capture": capture})
        while True:
            value = json.loads(ws.recv(timeout=5))
            if value.get("type") == "transcript" and value.get("capture") == capture:
                events.append(value)
                if value.get("final") and value.get("review_required"):
                    finish_to_transcript_ms = (time.perf_counter() - finished) * 1000
                    break
            elif value.get("type") == "cadence":
                cadence_events.append(value)
            elif value.get("type") in {"error", "capture-error"}:
                raise ValueError("lab-capture-failed")
        latencies = []
        for _ in range(runs):
            began = time.perf_counter()
            send(ws, {"type": "text", "text": "preview style friend"})
            while True:
                value = json.loads(ws.recv(timeout=3))
                if value.get("type") == "reply":
                    if value.get("action_id") or value.get("text") != preview_profile("friend"):
                        raise ValueError("unexpected-style-preview")
                    latencies.append((time.perf_counter() - began) * 1000)
                    send(ws, {"type": "interrupt", "generation": value["generation"], "heard": 0})
                    break
            while json.loads(ws.recv(timeout=3)).get("type") != "interrupted":
                pass
    return {
        "evidence": "synthetic WAV over actual loopback WebSocket to offline ASR; typed style preview timing",
        "transcript": events[-1]["text"],
        "pcm_frames": len(frames),
        "transcript_events": len(events),
        "analysis_mode": ready.get("analysis", {}).get("mode", "off"),
        "cadence_updates": len(cadence_events),
        "extra_silence_updates": sum(e.get("extra_silence_ms") == 200 for e in cadence_events),
        "capture_finish_to_transcript_ms": finish_to_transcript_ms,
        "style_preview_roundtrip": summary(latencies),
        "speech_playback": "not performed by this probe",
        "external_execution": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url-file", type=Path, required=True)
    parser.add_argument("--synthetic-audio", type=Path, required=True)
    parser.add_argument("--runs", type=int, choices=range(1, 11), default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = probe(args.url_file, args.synthetic_audio, args.runs)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2)
    print(json.dumps(report, indent=2))

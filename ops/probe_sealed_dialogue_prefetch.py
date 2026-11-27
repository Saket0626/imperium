"""Measure a *silent* first-sentence prefetch against full-reply synthesis.

No partial model reply is ever presented. An explicitly admitted, synthetic,
tool-free ordinary dialogue lane may prepare PCM in memory; first signal is
eligible only after the existing ChatReasoner has validated the entire JSON
and the exact first range still matches. This is an isolated experiment, not
an implementation of speculative speech or a production intent classifier.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack, closing, contextmanager
import http.client
import json
import math
from pathlib import Path
import re
import secrets
from statistics import median
import struct
import threading
import time
from unittest.mock import patch

import run_shared_voice_studio as studio

from imperium.pilot import reasoning
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.reasoning import Cancellation, ChatReasoner
from imperium.pilot.supervision import RuntimeLock


FIXTURES = (
    (
        "rainy-day",
        "I have a quiet afternoon and it is raining. Suggest two small things I might enjoy doing indoors.",
    ),
    (
        "curious-child",
        "Explain why shadows get longer when the sun is low, in two or three conversational sentences.",
    ),
    (
        "practice",
        "I'm finding the guitar chord changes clumsy. Offer one practical suggestion and one encouraging observation.",
    ),
)
PREFIX = re.compile(r'^\s*\{\s*"action"\s*:\s*null\s*,\s*"reply"\s*:\s*"')
RANGE = re.compile(r"[^.!?]*[.!?]+\s*|[^.!?]+$")
WORK_WORDS = re.compile(
    r"\b(?:sent|submitted|booked|scheduled|paid|approved|verified|checked|emailed|account|calendar|urgent|diagnos\w*)\b",
    re.I,
)


def first_range(text):
    match = RANGE.match(text)
    return match.group() if match and 0 < len(match.group()) <= 180 else None


def candidate(raw):
    """Strictly decode a stable first range; never interpret it as authority."""
    opening = PREFIX.match(raw)
    if not opening:
        return None
    data = raw[opening.end() :]
    escaped, closed = False, False
    for i, value in enumerate(data):
        if escaped:
            escaped = False
        elif value == "\\":
            escaped = True
        elif value == '"':
            data = data[:i]
            closed = True
            break
    try:
        text = json.loads('"' + data + '"')
        text.encode("utf-8")
    except (ValueError, UnicodeError):
        return None
    part = first_range(text)
    # Require the next non-space character or the actual end quote; don't
    # release a changing run of punctuation/spaces from a partial fragment.
    if not part or (len(part) == len(text) and not closed) or not re.search(r"[.!?]\s*$", part):
        return None
    if len(part.split()) < 5 or WORK_WORDS.search(part) or any(ord(ch) < 32 for ch in part):
        return None
    return part


class DeltaObserver:
    def __init__(self, observe):
        self.observe = observe
        self.pending = bytearray()
        self.content = ""
        self.disabled = False

    def feed(self, data):
        if self.disabled:
            return
        self.pending.extend(data)
        try:
            while b"\n" in self.pending:
                line, rest = self.pending.split(b"\n", 1)
                self.pending = bytearray(rest)
                if not line.startswith(b"data: ") or line[6:].strip() == b"[DONE]":
                    continue
                event = reasoning._strict_json(line[6:].decode("utf-8"))
                choices = event.get("choices", [])
                if not choices:
                    continue
                if len(choices) != 1:
                    raise ValueError
                delta = choices[0].get("delta", {})
                if delta.get("tool_calls") or delta.get("function_call"):
                    raise ValueError
                fragment = delta.get("content") or ""
                if type(fragment) is not str:
                    raise ValueError
                self.content += fragment
                if len(self.content) > 16384:
                    raise ValueError
                self.observe(self.content)
            if len(self.pending) > 8192:
                raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
            self.disabled = True


def observe_transport(observer):
    """Tap actual SSE bytes; leave the existing final parser in control."""
    original = http.client.HTTPConnection

    class Response:
        def __init__(self, inner):
            self.inner = inner

        def __getattr__(self, name):
            return getattr(self.inner, name)

        def read1(self, size):
            data = self.inner.read1(size)
            if self.inner.getheader("Content-Type", "").split(";")[0] == "text/event-stream":
                observer.feed(data)
            return data

    class Connection(original):
        def getresponse(self):
            return Response(super().getresponse())

    return patch.object(reasoning.http.client, "HTTPConnection", Connection)


class SealedPcm:
    """Bounded in-memory preparation, no player and no output authority."""

    def __init__(self, renderer, text, clock, live):
        self.text = text
        self.clock, self.live = clock, live
        self.cancel = threading.Event()
        self.first = None
        self.complete = None
        self.error = None
        self.data = bytearray()
        self.worker = threading.Thread(target=self._render, args=(renderer,), daemon=True)
        self.worker.start()

    def _render(self, renderer):
        try:
            with closing(
                renderer.stream(self.text, current=lambda: self.live() and not self.cancel.is_set())
            ) as chunks:
                for frame in chunks:
                    if not self.live() or self.cancel.is_set():
                        return
                    self.data.extend(frame)
                    if len(self.data) > 960000:
                        raise LocalSpeechError("prefetch-oversize")
                    if self.first is None and any(abs(v) >= 300 for (v,) in struct.iter_unpack("<h", frame)):
                        self.first = self.clock()
                if self.live() and not self.cancel.is_set() and self.first is not None:
                    self.complete = self.clock()
        except LocalSpeechError as error:
            self.error = type(error).__name__

    def eligible(self, final, validated_at):
        # Final validation and current binding are non-negotiable. This
        # prototype waits for successful transport completion too; partial
        # PCM from a failed prefetch never becomes eligible.
        if not self.live() or self.cancel.is_set() or final != self.text:
            return None
        self.worker.join(20)
        if self.worker.is_alive() or self.error or self.complete is None or self.first is None:
            return None
        if not self.live() or self.cancel.is_set():
            return None
        return max(validated_at, self.complete)

    def close(self):
        self.cancel.set()
        self.worker.join(2)
        self.data.clear()


def trial(reasoner, renderer, fixture, mode, repeat):
    name, text = fixture
    began = time.perf_counter()
    retired = threading.Event()

    def clock():
        return (time.perf_counter() - began) * 1000

    def live():
        return not retired.is_set()

    prepared = None
    candidate_at = None
    proposed = None

    def observe(raw):
        nonlocal prepared, candidate_at, proposed
        if candidate_at is not None or not live():
            return
        part = candidate(raw)
        if part is not None:
            candidate_at, proposed = clock(), part
            if mode == "sealed-prefetch":
                prepared = SealedPcm(renderer, part, clock, live)

    observer = DeltaObserver(observe)
    cancellation = Cancellation()
    metrics = {}
    try:
        with observe_transport(observer):
            plan, _ = reasoner.respond(
                history=[{"role": "user", "content": text}],
                memories=[],
                capabilities={},
                now="2026-11-25T15:00:00+00:00",
                timezone="America/Chicago",
                channel="voice",
                cancellation=cancellation,
                metrics=metrics,
            )
        validated_at = clock()
        assert plan["action"] is None and plan["reply"].strip()
        final_range = first_range(plan["reply"])
        exact = proposed is not None and proposed == final_range
        row = {
            "fixture": name,
            "mode": mode,
            "repeat": repeat,
            "final_validated_ms": validated_at,
            "candidate_ms": candidate_at,
            "candidate_exact": exact,
            "reply_chars": len(plan["reply"]),
            "reply": plan["reply"],
            "model_metrics": metrics,
            "release_ms": None,
            "candidate_complete_ms": None,
            "first_signal_ms": None,
            "prefetch_reused": False,
            "external_actions": 0,
        }
        if prepared is not None:
            release = prepared.eligible(final_range, validated_at)
            row["candidate_complete_ms"] = prepared.complete
            if release is not None:
                row["release_ms"] = release
                row["first_signal_ms"] = prepared.first
                row["prefetch_reused"] = True
            prepared.close()
            prepared = None
        if row["release_ms"] is None and final_range:
            # Baseline: reproduce the actual streaming renderer's first
            # signal only after full validation. Read to terminal completion
            # for integrity, but signal time is the earliest usable PCM.
            with closing(renderer.stream(final_range, current=live)) as chunks:
                for frame in chunks:
                    if row["first_signal_ms"] is None and any(
                        abs(v) >= 300 for (v,) in struct.iter_unpack("<h", frame)
                    ):
                        row["first_signal_ms"] = clock()
            row["release_ms"] = row["first_signal_ms"]
        assert row["release_ms"] is not None and row["release_ms"] >= validated_at
        return row
    finally:
        retired.set()
        cancellation.cancel()
        if prepared is not None:
            prepared.close()


def stats(values):
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "median_ms": round(median(ordered), 1) if ordered else None,
        "p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1], 1) if ordered else None,
    }


def analyze(rows):
    """Keep measured terminal seal and streaming-equivalent timing separate."""
    result = {}
    for mode in ("buffered", "sealed-prefetch"):
        selected = [r for r in rows if r["mode"] == mode]
        # If exact model validation has happened, an already-ready PCM
        # fragment could start under the current production transport's
        # normal partial-synthesis policy. This is retrospective potential,
        # not rendered audio or actual playback evidence.
        streaming = [max(r["final_validated_ms"], r["first_signal_ms"]) for r in selected]
        result[mode] = {
            "terminal_seal_release": stats([r["release_ms"] for r in selected]),
            "validation": stats([r["final_validated_ms"] for r in selected]),
            "terminal_seal_post_validation_wait": stats(
                [r["release_ms"] - r["final_validated_ms"] for r in selected]
            ),
            "streaming_equivalent_post_validation_wait": stats(
                [release - r["final_validated_ms"] for release, r in zip(streaming, selected)]
            ),
            "candidate_lead_before_final": stats(
                [
                    r["final_validated_ms"] - r["candidate_ms"]
                    for r in selected
                    if r["candidate_ms"] is not None
                ]
            ),
            "reused": sum(bool(r["prefetch_reused"]) for r in selected),
            "complete_before_validation": sum(
                r.get("candidate_complete_ms") is not None
                and r["candidate_complete_ms"] <= r["final_validated_ms"]
                for r in selected
            ),
        }
    return result


@contextmanager
def serve_pocket(stop):
    """Reuse the tracked shared Studio's pinned local process contract."""
    studio.validate_pocket(stop)
    port = studio.ports(1)[0]
    speech = None
    try:
        speech = studio.start_process(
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
        studio.wait_until(lambda: studio.pocket_health(port), [speech], stop, 45, "local-speech-not-ready")
        yield port
    finally:
        studio.stop_process(speech, timeout=12)
        if speech is not None and (speech.poll() is None or not studio.socket_closed(port)):
            raise studio.StudioError("owned-prefetch-speech-cleanup-unverified")


def run(args, output, stop):
    port = studio.ports(1)[0]
    key = secrets.token_urlsafe(36)
    environment = studio.isolated_environment(key)
    python, child_environment = studio.python_executable(environment)
    config = studio.model_configuration(output / "model-state", port, 6, 4096, args.device)
    config_file = output / "model.json"
    config_file.write_text(json.dumps(config), encoding="utf-8")
    child = None
    try:
        child = studio.start_process(
            [python, "-m", "imperium.pilot.cli", "--config", str(config_file), "model-run", "--supervised"],
            child_environment,
            input_pipe=True,
        )
        studio.wait_until(
            lambda: model_health(config, environment=environment)["ready"],
            [child],
            stop,
            180,
            "prefetch-model-unavailable",
        )
        studio.probe_with_stop(synthetic_probe, config, key, stop, child, Cancellation())
        reasoner = ChatReasoner(
            config["reasoning"]["endpoint"], "vance-local", api_key=key, timeout=60, max_tokens=384
        )
        with serve_pocket(stop) as speech_port:
            renderer = PocketSpeech(speech_port)
            renderer.render("Ready.", current=lambda: True)
            rows = []
            for repeat in range(args.repeats):
                for fixture in FIXTURES:
                    modes = (
                        ("buffered", "sealed-prefetch")
                        if repeat % 2 == 0
                        else ("sealed-prefetch", "buffered")
                    )
                    for mode in modes:
                        if stop.is_set():
                            raise studio.StudioStopped
                        row = trial(reasoner, renderer, fixture, mode, repeat)
                        rows.append(row)
                        print(
                            json.dumps({k: v for k, v in row.items() if k not in {"reply", "model_metrics"}}),
                            flush=True,
                        )
            reasoner.close()
        summary = analyze(rows)
        report = {
            "evidence": "Actual local ChatReasoner + Qwen SSE and Pocket PCM, no playback. Release time is counterfactual safe availability; no speculative audio, tool or external action.",
            "device": args.device,
            "rows": rows,
            "summary": summary,
            "spend": 0,
        }
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2), flush=True)
    finally:
        studio.stop_process(child, cooperative=True, timeout=12)
        if child is not None and child.poll() is None or not studio.socket_closed(port):
            raise studio.StudioError("owned-prefetch-model-cleanup-unverified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "vulkan"), default="vulkan")
    parser.add_argument("--repeats", type=int, choices=range(1, 4), default=2)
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

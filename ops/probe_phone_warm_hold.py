"""Test a reversible hold on unsent phone audio, using signed synthetic calls only."""

import argparse
import json
import os
from pathlib import Path
from threading import Event, Thread
from time import perf_counter, sleep
from typing import Any
from unittest.mock import patch

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from owned_process_audio import clock_ms, measure
from probe_phone_decoder_holdout import run_case
from probe_phone_interruptions_shadow import shadow_capture
from probe_phone_playback_pause import TimedPause
from probe_phone_render_stop import Receiver, calibration_evidence, render_evidence
from probe_phone_warm_shadow import CallClock, WarmShadow, holdouts
from vosk import Model, SetLogLevel


HOLD_SECONDS = 0.50
CUE_MAX_AGE_SECONDS = 0.10
INJECT_AFTER_SECONDS = 0.34


class CueHold:
    def __init__(self, shadow, mode):
        self.shadow, self.mode = shadow, mode
        self.submit = bandwidth_speech_host._Call._submit_audio
        self.armed_at: float | None = None
        self.cue_at: float | None = None
        self.resumed_at: float | None = None
        self.samples_at_hold: int | None = None
        self.estimated_queued_ms: float | None = None

    def __call__(self, call, now):
        binding = (call.generation, call.carrier_generation, call.context)
        matches = (
            self.shadow.playback_binding == binding and call.stream.generation == call.carrier_generation
        )
        capture = call.capture
        now_perf = perf_counter()
        if (
            matches
            and self.armed_at is None
            and self.mode != "shadow-only"
            and call.metrics.get("kind") == "reply"
            and call.progress is None
            and call.status is None
            and call.playback_yield is None
            and capture is not None
            and capture.watch
            and capture.finishing_at is None
            and -0.06 <= now - capture.last_voice_at <= 0.28
        ):
            if self.mode == "injected-hold":
                started = self.shadow.clock.started
                cue = now_perf if started is not None and now_perf - started >= INJECT_AFTER_SECONDS else None
            else:
                cue = self.shadow.current_wait()
            if cue is not None and 0 <= now_perf - cue <= CUE_MAX_AGE_SECONDS:
                self.cue_at, self.armed_at = cue, now_perf
                self.samples_at_hold = call.metrics["submitted_samples"]
                self.estimated_queued_ms = max(0, call.stream.estimated_playback_end - now) * 1000
                call.playback_yield = TimedPause(now, HOLD_SECONDS)
        before = call.metrics.get("submitted_samples", 0)
        self.submit(call, now)
        if (
            matches
            and self.armed_at is not None
            and self.resumed_at is None
            and call.metrics.get("submitted_samples", 0) > before
        ):
            self.resumed_at = perf_counter()

    def report(self):
        clock = self.shadow.clock
        return {
            "armed": self.armed_at is not None,
            "cue_to_hold_ms": clock.elapsed(self.cue_at, self.armed_at),
            "onset_to_hold_ms": clock.elapsed(clock.onset, self.armed_at),
            "hold_to_clear_ms": clock.elapsed(self.armed_at, clock.clear),
            "hold_to_resumed_submission_ms": clock.elapsed(self.armed_at, self.resumed_at),
            "submitted_at_hold_samples": self.samples_at_hold,
            "estimated_queued_ms": self.estimated_queued_ms,
        }


def probe(model, synthesize, opening, case, mode, packets):
    clock = CallClock()
    shadow = WarmShadow(model, case.reply, clock, stall_ms=0)
    hold = CueHold(shadow, mode)
    begun = clock_ms()
    with (
        Receiver() as receiver,
        shadow,
        shadow_capture(shadow),
        patch.object(bandwidth_speech_host._Call, "_submit_audio", lambda call, now: hold(call, now)),
    ):

        def receive(kind, payload):
            shadow.observe_playback(kind, payload)
            receiver.observe(kind, payload)

        result = run_case(
            model,
            synthesize,
            opening,
            case,
            before_stimulus=shadow.begin,
            playback_observer=receive,
        )
        sleep(0.35)
        ended = clock_ms()
    expected = "wait" if case.name.startswith("friday-") else None
    rendered = render_evidence(receiver, [packet for packet in packets if begun <= packet[0] < ended])
    return {
        **result,
        "arm": mode,
        "hold": hold.report(),
        "shadow": shadow.report(expected),
        "render": rendered,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", action="append")
    parser.add_argument("--inject", action="store_true", help="Compare one injected false cue with baseline")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new evidence file")
    if args.inject and args.case != ["two-acknowledgments"]:
        parser.error("The injected cue is defined for the two-acknowledgments fixture")
    SetLogLevel(-1)
    model = Model(str(args.model))
    ready, stop = Event(), Event()
    audio: dict[str, Any] = {}
    worker = Thread(target=measure, args=(os.getpid(), ready, stop, audio), kwargs={"stereo_levels": True})
    worker.start()
    rows = []
    try:
        if not ready.wait(8) or "started_ms" not in audio:
            raise RuntimeError(str(audio.get("error", "process-scoped capture did not start")))
        calibration, passed = calibration_evidence(audio["packets"])
        with args.output.open("x", encoding="utf-8") as output, WindowsPhoneSynthesizer() as synthesize:
            output.write(json.dumps({"calibration": calibration, "passed": passed}) + "\n")
            if not passed:
                raise RuntimeError("digital playback calibration did not pass")
            fixtures = holdouts(synthesize, args.waveforms)
            if args.case:
                fixtures = [case for case in fixtures if case.name in args.case]
                if {case.name for case in fixtures} != set(args.case):
                    parser.error("Unknown case name")
            opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
            arms = ("shadow-only", "injected-hold" if args.inject else "cue-hold")
            for index, case in enumerate(fixtures):
                for mode in arms if index % 2 == 0 else arms[::-1]:
                    row = probe(model, synthesize, opening, case, mode, audio["packets"])
                    rows.append(row)
                    output.write(json.dumps(row) + "\n")
                    output.flush()
                    print(case.name, mode, row["grade"], row["hold"], flush=True)
    finally:
        stop.set()
        worker.join(8)
        if worker.is_alive() or audio.get("stop_hr") not in (None, 0):
            raise RuntimeError("digital capture failed to exit cleanly")
        if audio.get("error"):
            raise RuntimeError(f"digital capture failed: {audio['error']}")
    if any(
        row["grade"] == "fixture-failure"
        or row["shadow"]["worker_error"]
        or not row["render"]["signal_packets"][0]
        or row["render"]["capture_timestamp_errors"]
        or row["render"]["capture_discontinuities"]
        for row in rows
    ):
        raise SystemExit(1)
    if args.inject:
        baseline, injected = rows
        resumed = injected["hold"]["hold_to_resumed_submission_ms"]
        if not (
            resumed is not None
            and 480 <= resumed <= 650
            and baseline["grade"] == injected["grade"] == "preserved"
            and baseline["received_before_clear_sha256"] == injected["received_before_clear_sha256"]
            and not injected["clear_events"]
            and injected["owner_turns"] == 1
        ):
            raise RuntimeError("injected hold did not expire into the exact original reply")


if __name__ == "__main__":
    main()

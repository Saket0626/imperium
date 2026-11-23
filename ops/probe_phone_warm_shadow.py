"""Observe warm interruption prefixes beside a signed synthetic phone call."""

import argparse
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
from threading import Condition, Event, Thread
from time import perf_counter, sleep
from typing import Any

from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_interruption import InterruptionGate, words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_early_voice_controls import PAUSE_WORDS
from probe_phone_decoder_holdout import Holdout, inputs, run_case
from probe_phone_interruptions_shadow import ShadowCapture, shadow_capture
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases, stats
from probe_warm_voice_prefix import CHECKPOINTS_MS, finalize_prefix, warm_decoder
from vosk import Model, SetLogLevel


class CallClock:
    def __init__(self):
        self.started: float | None = None
        self.onset: float | None = None
        self.clear: float | None = None

    def begin(self, _source_start):
        self.started = perf_counter()

    def observe(self, kind, _payload):
        if kind == "caller-onset":
            self.onset = perf_counter()
        elif kind == "clear" and self.clear is None:
            self.clear = perf_counter()

    @staticmethod
    def elapsed(start, end):
        return round((end - start) * 1000, 3) if start is not None and end is not None else None


class WarmShadow(ShadowCapture):
    """One prewarmed decoder with a single replaceable pending prefix."""

    def __init__(self, model, reply, clock, *, stall_ms):
        super().__init__()
        self.model, self.reply, self.clock = model, reply, clock
        self.stall_ms = stall_ms
        self.condition = Condition()
        self.ready = Event()
        self.pending: tuple[int, bytes, float] | None = None
        self.closed = self.matched = False
        self.error: str | None = None
        self.setup_ms: float | None = None
        self.replaced = self.discarded_on_retire = 0
        self.steps: list[dict[str, Any]] = []
        self.checkpoints = iter(CHECKPOINTS_MS)
        self.checkpoint = next(self.checkpoints, None)
        self.worker = Thread(target=self.run, name="synthetic-phone-warm-asr", daemon=True)

    def __enter__(self):
        self.worker.start()
        if not self.ready.wait(8) or self.error:
            self.__exit__()
            raise RuntimeError(self.error or "warm shadow setup timed out")
        return self

    def __exit__(self, *_):
        self.retire()
        self.worker.join(5)
        if self.worker.is_alive():
            raise RuntimeError("warm shadow worker did not stop")

    def retire(self):
        with self.condition:
            self.closed = True
            self.discarded_on_retire += int(self.pending is not None)
            self.pending = None
            self.condition.notify()

    def observe_playback(self, kind, payload):
        self.clock.observe(kind, payload)
        if kind == "clear":
            self.retire()

    def current_wait(self):
        with self.condition:
            if self.closed or not self.matched:
                return None
            step = self.steps[-1]
            return step["ready_at"] if step["command"] == "wait" else None

    def begin(self, pcmu_start):
        self.clock.begin(pcmu_start)
        super().begin(pcmu_start)

    def observe(self, frame, residual):
        if self.checkpoint is None or self.closed or self.matched or self.error:
            return
        super().observe(frame, residual)
        while self.checkpoint is not None and len(self.residual) >= self.checkpoint * 32:
            with self.condition:
                if self.matched or self.closed:
                    return
                self.replaced += int(self.pending is not None)
                self.pending = (self.checkpoint, bytes(self.residual[: self.checkpoint * 32]), perf_counter())
                self.condition.notify()
            self.checkpoint = next(self.checkpoints, None)

    def run(self):
        try:
            start = perf_counter()
            decoder = warm_decoder(self.model)
            self.setup_ms = self.clock.elapsed(start, perf_counter())
            self.ready.set()
            gate = InterruptionGate()
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.pending is not None or self.closed)
                    if self.closed:
                        return
                    pending, self.pending = self.pending, None
                assert pending is not None
                checkpoint, pcm, submitted = pending
                decode_start = perf_counter()
                if self.stall_ms and not self.steps:
                    sleep(self.stall_ms / 1000)
                text, final = finalize_prefix(decoder, pcm)
                decoder.Reset()
                tokens = words(text)
                command = None
                if tokens and tokens[0] in PAUSE_WORDS and gate.offer(text, final=final, reply=self.reply):
                    command = tokens[0]
                ready_at = perf_counter()
                self.steps.append(
                    {
                        "source_ms": checkpoint,
                        "submitted_at": submitted,
                        "ready_at": ready_at,
                        "queue_ms": self.clock.elapsed(submitted, decode_start),
                        "work_ms": self.clock.elapsed(decode_start, ready_at),
                        "prefix_sha256": sha256(pcm).hexdigest(),
                        "command": command,
                    }
                )
                if command is not None:
                    with self.condition:
                        self.matched = True
                    return
        except Exception as error:
            self.error = type(error).__name__
        finally:
            self.ready.set()

    def report(self, expected):
        steps = []
        verdict = "missed" if expected else "no-command"
        for step in self.steps:
            submitted, ready = step["submitted_at"], step["ready_at"]
            timing = {
                "offered_from_stimulus_ms": self.clock.elapsed(self.clock.started, submitted),
                "ready_from_caller_ms": self.clock.elapsed(self.clock.onset, ready),
                "ahead_of_clear_ms": self.clock.elapsed(ready, self.clock.clear),
            }
            if step["command"]:
                if step["command"] != expected:
                    verdict = "false-command"
                elif self.clock.onset is None or submitted < self.clock.onset:
                    verdict = "before-caller"
                elif self.clock.clear is not None and ready >= self.clock.clear:
                    verdict = "after-clear"
                else:
                    verdict = "early-command"
            steps.append({key: value for key, value in step.items() if not key.endswith("_at")} | timing)
        return {
            "expected_command": expected,
            "verdict": verdict,
            "setup_ms": self.setup_ms,
            "replaced_pending": self.replaced,
            "discarded_on_retire": self.discarded_on_retire,
            "worker_error": self.error,
            "steps": steps,
        }


def holdouts(synthesize, waveforms):
    silence = b"\xff" * 8000
    stronger_return = (640, 0.55, "jump-then-hold")
    noise = next(phone(pcm) for row, pcm in load_cases(waveforms) if row["case"] == "continuous-noise")
    acknowledgment = synthesize(
        {"text": "Yeah.", "voice": {"voice_id": "sapi:Microsoft David Desktop"}}, Cancellation()
    )
    return inputs(synthesize, waveforms) + [
        Holdout("returned-audio-only", silence, None),
        Holdout("continuous-noise", noise, None),
        Holdout("short-affirmation", acknowledgment, None),
        Holdout(
            "returned-literal-wait",
            silence,
            None,
            "Wait here while I check the list. Then I can read the next item out loud.",
            stronger_return,
        ),
        Holdout(
            "returned-weight-homophone",
            silence,
            None,
            "Weight matters on this list. I can read the next item out loud.",
            stronger_return,
        ),
    ]


def probe(model, synthesize, opening, case, *, enabled, stall_ms):
    clock = CallClock()
    shadow = WarmShadow(model, case.reply, clock, stall_ms=stall_ms) if enabled else None
    with (
        shadow if shadow else nullcontext(),
        shadow_capture(shadow) if shadow else nullcontext(),
    ):
        result = run_case(
            model,
            synthesize,
            opening,
            case,
            before_stimulus=shadow.begin if shadow else clock.begin,
            playback_observer=shadow.observe_playback if shadow else clock.observe,
        )
    expected = "wait" if case.name.startswith("friday-") else None
    return {
        "arm": "warm-shadow" if shadow else "streaming-only",
        "stall_ms": stall_ms if shadow else 0,
        "clear_from_caller_ms": clock.elapsed(clock.onset, clock.clear),
        "shadow": shadow.report(expected) if shadow else None,
        **result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", action="append")
    parser.add_argument("--stall-first-ms", type=int, choices=(0, 550), default=0)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh report path")
    SetLogLevel(-1)
    model = Model(str(args.model))
    rows = []
    with WindowsPhoneSynthesizer() as synthesize, args.output.open("x", encoding="utf-8") as output:
        fixtures = holdouts(synthesize, args.waveforms)
        if args.case:
            fixtures = [case for case in fixtures if case.name in args.case]
            if {case.name for case in fixtures} != set(args.case):
                parser.error("Unknown case name")
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        for index, case in enumerate(fixtures):
            for enabled in (False, True) if index % 2 == 0 else (True, False):
                row = probe(model, synthesize, opening, case, enabled=enabled, stall_ms=args.stall_first_ms)
                rows.append(row)
                output.write(json.dumps(row) + "\n")
                output.flush()
                verdict = row["shadow"]["verdict"] if row.get("shadow") else None
                print(case.name, row["arm"], row["grade"], verdict, flush=True)
    queue = [step["queue_ms"] for row in rows if row["shadow"] for step in row["shadow"]["steps"]]
    print(json.dumps({"rows": len(rows), "queue_ms": stats(queue) if queue else None}))
    if any(
        row["grade"] == "fixture-failure" or row["shadow"] and row["shadow"]["worker_error"] for row in rows
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

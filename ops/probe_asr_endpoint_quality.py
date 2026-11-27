"""Matched end-of-turn policies on real offline ASR over authored speech.

Only local Windows synthetic voices and the existing Vosk model are used.
This is a source-clock replay of the production server policy: it supplies
annotated silence (not a browser VAD measurement), observes the actual
combined ASR text every 100 ms, and compares suggestions on identical input.
No owner microphone, reasoning model, provider, account or external writes.
"""

from __future__ import annotations

import argparse
import audioop
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import random
import re
import statistics
import subprocess
import time
import types
import wave

from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot import voice_endpoint
from imperium.pilot.voice_endpoint import EndpointPolicy


ROOT = Path(__file__).resolve().parents[1]
BASELINE = "423c173563ba47ebf6e57d4364ba3d2e974b59b8"
SOURCE_PATH = "prototype/imperium/pilot/voice_endpoint.py"
VOICES = ("Microsoft David Desktop", "Microsoft Zira Desktop")
RATE = 16000
FRAME_BYTES = 3200  # production recognizer's 100 ms packets


@dataclass(frozen=True)
class Case:
    name: str
    before: str
    after: str = ""
    gap_ms: int = 0


CASES = (
    Case("ordinary-finished", "What time is the meeting?"),
    Case("finished-stranded-for", "What is that for?"),
    Case("finished-stranded-to", "Who were you talking to?"),
    Case("finished-stranded-on", "What are we working on?"),
    # Identical complete-sounding prefix can still be followed by more words.
    Case("stranded-for-continuation", "What is that for?", "The meeting tomorrow.", 1450),
    Case("stranded-to-continuation", "Who were you talking to?", "When I called.", 1450),
    Case("short-if-gap", "Let me know if", "Thursday works for Joe.", 650),
    Case("long-if-gap", "Let me know if", "Thursday works for Joe.", 1450),
    Case("long-whether-gap", "Check whether", "I have anything on Friday.", 1450),
    Case("long-unless-gap", "I can go unless", "The meeting changes.", 1450),
    Case("long-until-gap", "We can wait until", "Friday morning.", 1450),
    Case("long-please-gap", "Could you please", "Send me the calendar summary?", 1450),
    Case("long-what-if-gap", "What if", "We do Friday morning instead?", 1450),
    Case("existing-hesitation", "I was thinking", "About Friday.", 1450),
    Case("existing-to-gap", "I need to", "Move the meeting to Friday.", 1450),
    Case("existing-correction", "Actually", "Make it Friday.", 1450),
    Case("complete-sounding-gap", "What time is the meeting?", "In Chicago.", 1450),
    Case("beyond-adaptive-budget", "Let me know if", "Thursday works for Joe.", 2300),
    Case("sentence-ending-please", "Send me the summary please."),
    Case("sentence-ending-while", "We can talk for a while."),
    Case("quoted-if", "The word is if."),
    Case("elliptical-please", "Could you please?"),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_synthetic(path):
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, RATE):
            raise ValueError("synthetic-16khz-mono-required")
        pcm = source.readframes(source.getnframes())
    blocks = [pcm[i : i + 640] for i in range(0, len(pcm) - 639, 640)]
    active = [i for i, block in enumerate(blocks) if audioop.rms(block, 2) >= 140]
    if not active:
        raise ValueError("synthetic-source-no-speech")
    return b"".join(blocks[max(0, active[0] - 2) : active[-1] + 3])


def render_corpus(output):
    corpus = output / "corpus"
    corpus.mkdir()
    jobs = {}
    for voice in VOICES:
        for case in CASES:
            for part in (case.before, case.after):
                if not part:
                    continue
                key = (voice, part)
                jobs[key] = {
                    "file": sha(f"{voice}:{part}".encode())[:24] + ".wav",
                    "voice": voice,
                    "speed": 1.0,
                    "parts": [{"text": part, "break_after_ms": 0}],
                }
    plan = output / "render-plan.json"
    plan.write_text(json.dumps({"version": 1, "jobs": list(jobs.values())}, indent=2), encoding="utf-8")
    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-File",
            str(ROOT / "ops/render_voice_eval.ps1"),
            "-Plan",
            str(plan),
            "-OutputDirectory",
            str(corpus),
        ],
        check=True,
        timeout=90,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return {key: read_synthetic(corpus / row["file"]) for key, row in jobs.items()}


def create_case(parts, case, voice, variant):
    left = parts[voice, case.before]
    right = parts[voice, case.after] if case.after else b""
    before_end = len(left) // 2
    after_start = before_end + case.gap_ms * RATE // 1000 if right else 0
    input_pcm = left + (bytes(case.gap_ms * RATE * 2 // 1000) + right if right else b"")
    speech_end = len(input_pcm) // 2
    pcm = input_pcm + bytes(RATE * 2 * 4)
    if variant == "quiet":
        pcm = audioop.mul(pcm, 2, 0.25)
    elif variant == "noise":
        rng = random.Random(230)
        from array import array

        values = array("h")
        values.frombytes(pcm)
        pcm = array("h", (max(-32768, min(32767, n + rng.randint(-200, 200))) for n in values)).tobytes()
    return pcm, before_end, after_start, speech_end


def trace(model, pcm):
    recognizer = OfflineRecognizer(model)
    segments = []
    observations = []
    for offset in range(0, len(pcm), FRAME_BYTES):
        block = pcm[offset : offset + FRAME_BYTES]
        final, text = recognizer.feed(block)
        if final and text:
            segments.append(text)
        combined = " ".join(segments + ([] if final else [text])).strip()
        observations.append(((offset + len(block)) // 2, combined))
    tail = recognizer.flush()
    return observations, " ".join(segments + ([tail] if tail else [])), recognizer.timing()


def estimate(
    policy_type, observations, left_end, right_start, speech_end, *, patience_ms=1100, explicit=False
):
    """Supply exact synthetic block annotations, not acoustic predictions."""
    policy = policy_type()
    latest_check = 0
    check_number = 0
    reasons = []
    for cursor, text in observations:
        policy.observe(text, cursor)
        # Capture the full continuation if one exists. This deliberately tests
        # the cost of stopping in the authored gap before it arrives.
        silence = (
            (cursor - left_end) / 16
            if right_start and left_end < cursor < right_start
            else max(0, (cursor - speech_end) / 16)
        )
        if silence <= patience_ms or cursor - latest_check < RATE / 5:
            continue
        latest_check = cursor
        check_number += 1
        decision = policy.check(f"{check_number:024x}", cursor, int(silence), patience_ms, explicit, 0)
        reasons.append({"cursor_ms": cursor / 16, "reason": decision["reason"], "finish": decision["finish"]})
        if decision["finish"]:
            return {
                "finish_sample": cursor,
                "latency_from_source_end_ms": (cursor - speech_end) / 16,
                "false_cutoff": bool(right_start and cursor < right_start),
                "observed_text": text,
                "checks": reasons,
            }
    return {
        "finish_sample": None,
        "latency_from_source_end_ms": None,
        "false_cutoff": None,
        "checks": reasons,
    }


def old_policy():
    source = subprocess.check_output(["git", "show", f"{BASELINE}:{SOURCE_PATH}"], cwd=ROOT)
    module = types.ModuleType("imperium.pilot._endpoint_baseline_fixture")
    module.__package__ = "imperium.pilot"
    exec(compile(source, SOURCE_PATH, "exec"), module.__dict__)  # exact frozen local Git baseline
    return module.EndpointPolicy, sha(source)


def fast_stranding_preview(base):
    class Preview(base):
        # Negative lab comparison only: a seemingly complete WH question
        # ending in a preposition might still be a partial thought.
        def _decide(self, cursor, silence_ms, patience_ms, explicit, extra_ms):
            tokens = re.findall(r"[^\W_]+", self.text.casefold())
            if (
                not explicit
                and len(tokens) >= 4
                and tokens[0] in {"what", "who", "which"}
                and tokens[-1] in {"for", "to", "on", "with", "about", "at"}
            ):
                # Keep the existing settling guard, only remove the 800 ms
                # stranded-preposition hold. Never used in the application.
                last_change_ms = (cursor - self.changed_at) / 16
                required = min(3000, patience_ms + extra_ms)
                missing = max(required - silence_ms, 250 - last_change_ms)
                return {
                    "finish": missing <= 0,
                    "retry_ms": max(80, min(250, round(missing))) if missing > 0 else 0,
                    "reason": "preview-stranding-shortcut",
                    "required_silence_ms": required,
                }
            return super()._decide(cursor, silence_ms, patience_ms, explicit, extra_ms)

    return Preview


def summarize(rows):
    """Grade actual stopped transcripts as well as source-clock suggestions."""

    def normalized(value):
        return " ".join(re.findall(r"[^\W_]+", (value or "").casefold()))

    by_case = {case.name: case for case in CASES}
    summary = {}
    for name in ("baseline", "current", "preview"):
        complete = [
            r[name]["latency_from_source_end_ms"]
            for r in rows
            if not r["gap_ms"] and r[name]["finish_sample"] is not None
        ]
        summary[name] = {
            "false_cutoffs": sum(r[name]["false_cutoff"] is True for r in rows),
            "gap_trials": sum(bool(r["gap_ms"]) for r in rows),
            "missing_finish": sum(r[name]["finish_sample"] is None for r in rows),
            "finished_turns": len(complete),
            "finished_median_ms": statistics.median(complete) if complete else None,
            "finished_max_ms": max(complete) if complete else None,
        }
    rescued = []
    delayed = []
    new_cutoffs = []
    shortcut_cutoffs = []
    for row in rows:
        label = {key: row[key] for key in ("case", "voice", "variant")}
        old, new, preview = (row[key] for key in ("baseline", "current", "preview"))
        if old["false_cutoff"] and new["false_cutoff"] is False:
            expected_suffix = normalized(by_case[row["case"]].after)
            suffix_tokens = expected_suffix.split()
            rescued.append(
                {
                    **label,
                    "baseline": old["stopped_transcript"],
                    "candidate": new["stopped_transcript"],
                    "expected_suffix": expected_suffix,
                    "exact_suffix_after_stop": bool(suffix_tokens)
                    and (
                        normalized(new["stopped_transcript"]).split()[-len(suffix_tokens) :] == suffix_tokens
                    ),
                }
            )
        if not old["false_cutoff"] and new["false_cutoff"]:
            new_cutoffs.append(label)
        if not old["false_cutoff"] and preview["false_cutoff"]:
            shortcut_cutoffs.append(label)
        if (
            not row["gap_ms"]
            and old["finish_sample"] is not None
            and new["finish_sample"] is not None
            and new["latency_from_source_end_ms"] > old["latency_from_source_end_ms"]
        ):
            delayed.append(
                {
                    **label,
                    "added_ms": new["latency_from_source_end_ms"] - old["latency_from_source_end_ms"],
                    "reference": row["reference"],
                }
            )
    summary["current_vs_baseline"] = {
        "saved_continuations": rescued,
        "saved_exact_suffix": sum(row["exact_suffix_after_stop"] for row in rescued),
        "added_cutoffs": new_cutoffs,
        "finished_turns_with_extra_wait": delayed,
        "stranding_shortcut_additional_cutoffs": shortcut_cutoffs,
        "explicit_same": sum(r["explicit_same"] for r in rows),
        "n": len(rows),
    }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--vosk", type=Path, default=ROOT / ".vance/assets/vosk-model-small-en-us-0.15")
    parser.add_argument(
        "--variants", nargs="+", choices=("clean", "quiet", "noise"), default=("clean", "quiet")
    )
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    parts = render_corpus(args.output)
    baseline, baseline_sha = old_policy()
    endpoint_path = Path(voice_endpoint.__file__ or "")
    if not endpoint_path.is_file():
        raise ValueError("source endpoint module required for exact A/B evidence")
    current_sha = sha(endpoint_path.read_bytes())
    preview = fast_stranding_preview(baseline)
    model = Model(str(args.vosk))
    rows = []
    for voice in VOICES:
        for case in CASES:
            for variant in args.variants:
                pcm, left_end, right_start, speech_end = create_case(parts, case, voice, variant)
                began = time.perf_counter()
                observations, transcript, timing = trace(model, pcm)
                row = {
                    "case": case.name,
                    "voice": voice,
                    "variant": variant,
                    "reference": (case.before + " " + case.after).strip(),
                    "full_transcript": transcript,
                    "input_sha256": sha(pcm),
                    "gap_ms": case.gap_ms,
                    "speech_end_ms": speech_end / 16,
                    "decode_wall_ms": (time.perf_counter() - began) * 1000,
                    "actual_asr": timing,
                }
                clipped = {}
                for name, policy in (
                    ("baseline", baseline),
                    ("current", EndpointPolicy),
                    ("preview", preview),
                ):
                    result = estimate(policy, observations, left_end, right_start, speech_end)
                    cursor = result["finish_sample"]
                    if cursor is not None and cursor not in clipped:
                        clipped[cursor] = trace(model, pcm[: cursor * 2])[1]
                    result["stopped_transcript"] = clipped.get(cursor)
                    row[name] = result
                # Explicitly chosen session patience overrides every advisory
                # rule; compare exact decisions, not only total counts.
                choice = {"patience_ms": 500, "explicit": True}
                row["explicit_same"] = estimate(
                    baseline, observations, left_end, right_start, speech_end, **choice
                ) == estimate(EndpointPolicy, observations, left_end, right_start, speech_end, **choice)
                rows.append(row)
                with (args.output / "completed.jsonl").open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(row) + "\n")
                print(
                    json.dumps(
                        {
                            "case": case.name,
                            "voice": voice,
                            "variant": variant,
                            "baseline_cut": row["baseline"]["false_cutoff"],
                            "current_cut": row["current"]["false_cutoff"],
                            "preview_cut": row["preview"]["false_cutoff"],
                            "observed": row["baseline"]["observed_text"]
                            if "observed_text" in row["baseline"]
                            else None,
                        }
                    ),
                    flush=True,
                )
    summary = summarize(rows)
    report = {
        "evidence": "Synthetic SAPI local Vosk trace, annotated silence and production endpoint-policy suggestions; not actual browser VAD, carrier, human audio or comfort evidence.",
        "baseline_revision": BASELINE,
        "baseline_sha256": baseline_sha,
        "current_sha256": current_sha,
        "rows": rows,
        "summary": summary,
        "spend": 0,
    }
    (args.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()

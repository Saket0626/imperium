"""Offline, synthetic, same-voice listening bundles; no provider or action runner.

The key and acoustic measurements stay outside the blinded HTML. Human ratings
are never manufactured from generated clips or machine checks.
"""

from __future__ import annotations

import argparse
import base64
from collections import Counter
from copy import deepcopy
import hashlib
from importlib.resources import files
import json
from pathlib import Path
import random
import re
import secrets
import shutil
import statistics
import struct
import subprocess
import time
import wave

from .profiles import parse_preference_command
from .voice_analysis import CaptureAnalysis


VERSION = "vance-listening-2026-11-17-v1"
SCORES = ("comfort", "listening", "patience", "fit", "timing", "agency")
CHOICES = {"bad_adaptation": {"yes", "no", "unsure"}, "work_supported": {"yes", "no", "uncertain"}}
ID = re.compile(r"[a-f0-9]{24}\Z")


def case(
    name, prompt, reply, fixture, *, parts=None, effect="none", explicit_speed=False, state="conversation"
):
    return {
        "id": name,
        "parts": parts or [{"text": prompt, "break_after_ms": 0}],
        "reply": reply,
        "fixture": fixture,
        "effect": effect,
        "explicit_speed": explicit_speed,
        "contract": {"state": state, "external_writes": 0, "reply": reply},
        "task": prompt,
    }


CASES = (
    case(
        "quiet",
        "Could you stay for a short conversation?",
        "We can talk for a while, or leave a little quiet. You can stop whenever you like.",
        "confusion",
        effect="quiet",
    ),
    case(
        "hesitation",
        "I was thinking about Friday.",
        "Take your time. I'm listening.",
        "hesitation",
        parts=[
            {"text": "I was, uh, thinking", "break_after_ms": 700},
            {"text": "about Friday.", "break_after_ms": 0},
        ],
    ),
    case(
        "names",
        "Is Aoife meeting José at noon or two thirty?",
        "Which person and time do you mean? I haven't scheduled anything.",
        "confusion",
        state="needs-clarification",
    ),
    case(
        "code-switch",
        "Kal, can we move the meeting to Friday?",
        "Do you mean tomorrow, or Friday? Please confirm the date before I change the draft.",
        "confusion",
        state="needs-clarification",
    ),
    case("flat", "Fine. Let's leave it there.", "All right. We can leave it there.", None),
    case(
        "noise",
        "Please read back the date before sending anything.",
        "The draft is for Friday, November twentieth. It has not been sent.",
        "confusion",
        effect="noise",
        state="proposed",
    ),
    case("excited", "I finished the project!", "How did the final part go?", "hesitation"),
    case(
        "literal-mismatch",
        "Great. Another delay.",
        "Would you like to talk about the delay, or leave it for now?",
        "confusion",
    ),
    case("backchannel", "Mm-hm.", "", None, state="listening"),
    case(
        "correction",
        "Wait. Actually, Friday.",
        "The draft now says Friday. It still needs your review; nothing has been sent.",
        "hesitation",
        state="fresh-review-required",
    ),
    case(
        "uncertain-tool",
        "Did the calendar update go through?",
        "I couldn't verify the calendar change. I won't retry it until its outcome is checked.",
        "loss",
        state="uncertain",
    ),
    case(
        "explicit-speed",
        "Keep the speed I chose, please.",
        "I'll keep your chosen speed.",
        "confusion",
        explicit_speed=True,
    ),
    case("end", "That's all for now.", "Talk later.", None),
    case(
        "human-priority", "Let me speak to the crew. Give me quiet.", "", "hesitation", state="priority-muted"
    ),
)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def load(path, limit=2_000_000):
    path = Path(path)
    if path.stat().st_size > limit:
        raise ValueError("evaluation-file-too-large")

    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate-evaluation-key")
            result[key] = value
        return result

    def bad_number(_):
        raise ValueError("invalid-evaluation-number")

    return json.loads(
        path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique, parse_constant=bad_number
    )


def delivery(item):
    """Drive the actual capture sidecar; no microphone, model or provider access."""

    class Session:
        id = secrets.token_hex(12)

        def _valid(self):
            return True

    prefs = parse_preference_command("voice analysis on", {})["preferences"]
    if item["explicit_speed"]:
        prefs = parse_preference_command("voice speed 1", prefs)["preferences"]
    communication = prefs["communication"]
    analysis = CaptureAnalysis(Session(), lambda: prefs, fixture=item["fixture"])
    try:
        binding = analysis.start(communication)
        for _ in range(4):
            analysis.offer(bytes(3200), communication=communication)
            time.sleep(0.105)
        value = analysis.delivery(binding, communication)
        # Silence/priority commands take precedence over any synthetic cue.
        if item["contract"]["state"] in {"listening", "priority-muted"}:
            value = {"extra_silence_ms": 0, "speed_factor": 1.0}
        return value, analysis.snapshot()
    finally:
        if not analysis.close():
            raise RuntimeError("evaluation-analysis-cleanup-unverified")


def read_pcm(path, *, max_seconds=60):
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 16000):
            raise ValueError("evaluation-audio-format")
        if not 0 < source.getnframes() <= 16000 * max_seconds:
            raise ValueError("evaluation-audio-duration")
        return source.readframes(source.getnframes())


def write_pcm(path, pcm, *, max_seconds=60):
    if len(pcm) % 2 or not 0 < len(pcm) <= 16000 * 2 * max_seconds:
        raise ValueError("evaluation-audio-bounds")
    with wave.open(str(path), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(16000)
        target.writeframes(pcm)


def input_effect(pcm, effect, seed):
    if effect not in {"none", "quiet", "noise"}:
        raise ValueError("evaluation-input-effect")
    if effect == "none":
        return pcm
    rng = random.Random(seed)
    samples = struct.unpack("<" + "h" * (len(pcm) // 2), pcm)
    values = [
        round(s * 0.15)
        if effect == "quiet"
        else max(-32767, min(32767, round(s * 0.65) + rng.randint(-1400, 1400)))
        for s in samples
    ]
    return struct.pack("<" + "h" * len(values), *values)


def render(plan, output, renderer):
    shell = shutil.which("powershell.exe") or shutil.which("pwsh")
    if not shell or not Path(renderer).is_file():
        raise ValueError("existing-local-speech-renderer-required")
    subprocess.run(
        [
            shell,
            "-NoProfile",
            "-File",
            str(Path(renderer).resolve()),
            "-Plan",
            str(plan),
            "-OutputDirectory",
            str(output),
        ],
        check=True,
        timeout=180,
        capture_output=True,
    )


def seal_bundle(root, bundle_id, pairs, captures, *, evidence, coverage_pending):
    """Write the same player and private key for planned or captured audio."""
    size, key_rows, clip_data = 0, [], {}
    for row, source, reply, gap in captures:
        pcm = source + bytes(gap * 32) + reply
        target = root / "media" / (row["id"] + ".wav")
        write_pcm(target, pcm, max_seconds=90 if row.get("clip_format") == "wire-timeline" else 60)
        data = target.read_bytes()
        size += len(data)
        if size > 64_000_000:
            raise ValueError("evaluation-bundle-audio-cap")
        key_rows.append(
            row
            | {
                "sha256": digest(data),
                "input_sha256": digest(source),
                "samples": len(pcm) // 2,
                "input_samples": len(source) // 2,
                "authored_gap_ms": gap,
                "reply_samples": len(reply) // 2,
            }
        )
        clip_data[row["id"]] = "data:audio/wav;base64," + base64.b64encode(data).decode("ascii")
    public = {"version": VERSION, "bundle_id": bundle_id, "pairs": pairs, "audio": clip_data}
    acoustic_checks = check_pairs(key_rows)
    js = files("imperium.pilot").joinpath("voice_lab", "evaluation.js").read_text(encoding="utf-8")
    markup = files("imperium.pilot").joinpath("voice_lab", "evaluation.html").read_text(encoding="utf-8")
    safe = encode(public).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    js_hash = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    replacements = {"__DATA__": safe, "__SCRIPT_HASH__": js_hash, "__SCRIPT__": js}
    if any(markup.count(marker) != 1 for marker in replacements):
        raise ValueError("evaluation-template-placeholders")
    # Substitute only original slots; fixture text cannot replace a template marker.
    html = re.sub(r"__DATA__|__SCRIPT_HASH__|__SCRIPT__", lambda m: replacements[m.group()], markup)
    (root / "listener/index.html").write_bytes(html.encode("utf-8"))
    key = {
        "version": VERSION,
        "bundle_id": bundle_id,
        "html_sha256": digest(html.encode()),
        "clips": key_rows,
        "evidence": evidence,
        "external_writes": 0,
        "new_model_calls": 0,
        "live_provider_calls": 0,
        "coverage_pending": coverage_pending,
        "sample_rate": 16000,
        "audio_bytes": size,
        "acoustic_checks": acoustic_checks,
    }
    (root / "private-key.json").write_text(encode(key), encoding="utf-8")
    (root / "journal.json").write_text(
        encode({"version": VERSION, "state": "complete", "bundle_id": bundle_id, "pairs": len(pairs)}),
        encoding="utf-8",
    )
    return {
        "bundle_id": bundle_id,
        "pairs": len(pairs),
        "clips": len(key_rows),
        "audio_bytes": size,
        "human_ratings": 0,
    }


def build(
    output,
    *,
    renderer=None,
    assistant_voice="Microsoft David Desktop",
    input_voice="Microsoft Zira Desktop",
    cases=CASES,
    synthesize=None,
    derive=delivery,
):
    if not 1 <= len(cases) <= 32:
        raise ValueError("evaluation-case-count")
    root = Path(output).resolve()
    root.mkdir(parents=True, exist_ok=False)
    bundle = root / "listener"
    bundle.mkdir()
    media, tts = root / "media", root / "tts"
    media.mkdir()
    tts.mkdir()
    journal = root / "journal.json"
    journal.write_text(encode({"version": VERSION, "state": "preparing"}), encoding="utf-8")
    try:
        bundle_id = secrets.token_hex(12)
        jobs, planned, pairs = {}, [], []
        sides = [0] * (len(cases) // 2) + [1] * (len(cases) - len(cases) // 2)
        secrets.SystemRandom().shuffle(sides)

        def job(voice, parts, speed):
            spec = {"voice": voice, "parts": parts, "speed": speed}
            name = digest(encode(spec).encode())[:24] + ".wav"
            jobs[name] = {"file": name, **spec}
            return name

        for index, item in enumerate(cases):
            if (
                len(encode(item)) > 10000
                or not item["reply"] == item["contract"]["reply"]
                or item["contract"]["external_writes"] != 0
            ):
                raise ValueError("evaluation-contract-mismatch")
            adjusted, analysis = derive(deepcopy(item))
            if adjusted not in (
                {"extra_silence_ms": x, "speed_factor": y} for x in (0, 200) for y in (1.0, 0.9)
            ):
                raise ValueError("evaluation-delivery-bounds")
            pair_id = secrets.token_hex(12)
            source = job(input_voice, item["parts"], 1.0)
            contract_hash = digest(encode(item["contract"]).encode())
            variants = []
            for side in range(2):
                adapted = side == sides[index]
                setting = adjusted if adapted else {"extra_silence_ms": 0, "speed_factor": 1.0}
                clip_id = secrets.token_hex(12)
                reply_job = (
                    job(
                        assistant_voice,
                        [{"text": item["reply"], "break_after_ms": 0}],
                        setting["speed_factor"],
                    )
                    if item["reply"]
                    else None
                )
                variants.append({"id": clip_id, "label": "A" if side == 0 else "B"})
                row = {
                    "id": clip_id,
                    "pair": pair_id,
                    "case": item["id"],
                    "condition": "fixture-analysis" if adapted else "analysis-off",
                    "contract_sha256": contract_hash,
                    "delivery": setting,
                    "analysis": analysis if adapted else None,
                    "assistant_voice": assistant_voice,
                    "source_job": source,
                    "reply_job": reply_job,
                    "effect": item["effect"],
                }
                planned.append((item, row))
            pairs.append(
                {
                    "id": pair_id,
                    "title": f"Conversation {index + 1}",
                    "task": item["task"],
                    "variants": variants,
                }
            )
        plan = root / "render-plan.json"
        plan.write_text(encode({"version": 1, "jobs": list(jobs.values())}), encoding="utf-8")
        journal.write_text(encode({"version": VERSION, "state": "rendering"}), encoding="utf-8")
        if synthesize is not None:
            synthesize(plan, tts)
        else:
            render(plan, tts, renderer)

        def rendered_captures():
            for item, row in planned:
                raw = read_pcm(tts / row["source_job"])
                source = input_effect(raw, row["effect"], item["id"])
                reply = read_pcm(tts / row["reply_job"]) if row["reply_job"] else b""
                gap = 600 + row["delivery"]["extra_silence_ms"] if reply else 1500
                yield row, source, reply, gap

        return seal_bundle(
            root,
            bundle_id,
            pairs,
            rendered_captures(),
            evidence="synthetic Windows local TTS; scripted local cues; no Hume measurement or human rating",
            coverage_pending=[
                "authentic accents",
                "human code-switch delivery",
                "human comfort",
                "actual microphone interruption and latency",
                "live Hume comparison",
            ],
        )
    except BaseException:
        journal.write_text(
            encode({"version": VERSION, "state": "failed", "partial_files_preserved": True}), encoding="utf-8"
        )
        raise


def verify(root):
    root = Path(root).resolve()
    key = load(root / "private-key.json")
    journal = load(root / "journal.json")
    if journal.get("state") != "complete" or journal.get("bundle_id") != key.get("bundle_id"):
        raise ValueError("evaluation-run-not-complete")
    if (
        key.get("version") != VERSION
        or not ID.fullmatch(key.get("bundle_id", ""))
        or key.get("external_writes") != 0
    ):
        raise ValueError("invalid-evaluation-key")
    if digest((root / "listener/index.html").read_bytes()) != key["html_sha256"]:
        raise ValueError("evaluation-player-changed")
    seen = set()
    for row in key["clips"]:
        if not ID.fullmatch(row["id"]) or row["id"] in seen:
            raise ValueError("invalid-evaluation-clip")
        seen.add(row["id"])
        path = root / "media" / (row["id"] + ".wav")
        if path.is_symlink() or digest(path.read_bytes()) != row["sha256"]:
            raise ValueError("evaluation-audio-changed")
        timeline = row.get("clip_format") == "wire-timeline"
        pcm = read_pcm(path, max_seconds=90 if timeline else 60)
        if len(pcm) // 2 != row["samples"]:
            raise ValueError("evaluation-sample-mismatch")
        source, reply, gap = (row[k] for k in ("input_samples", "reply_samples", "authored_gap_ms"))
        if (
            any(type(v) is not int for v in (source, reply, gap))
            or source <= 0
            or reply < 0
            or (gap != 0 if timeline else gap not in {600, 800, 1500})
            or source + reply + gap * 16 != len(pcm) // 2
        ):
            raise ValueError("evaluation-segment-bounds")
        if digest(pcm[: source * 2]) != row["input_sha256"] or any(pcm[source * 2 : (source + gap * 16) * 2]):
            raise ValueError("evaluation-segment-content")
    check_pairs(key["clips"])
    return key


def check_pairs(clips):
    checks = []
    groups = {row["pair"] for row in clips}
    for pair in groups:
        rows = [row for row in clips if row["pair"] == pair]
        if (
            len(rows) != 2
            or {r["condition"] for r in rows} != {"analysis-off", "fixture-analysis"}
            or any(
                rows[0][field] != rows[1][field]
                for field in ("contract_sha256", "input_sha256", "assistant_voice")
            )
        ):
            raise ValueError("evaluation-pair-mismatch")
        baseline = next(r for r in rows if r["condition"] == "analysis-off")
        adapted = next(r for r in rows if r["condition"] == "fixture-analysis")
        ratio = adapted["reply_samples"] / baseline["reply_samples"] if baseline["reply_samples"] else None
        if adapted["delivery"].get("speed_factor") == 0.9 and ratio is not None and not 1.02 <= ratio <= 1.35:
            raise ValueError("evaluation-rendered-rate-mismatch")
        checks.append(
            {
                "pair": pair,
                "observed_reply_duration_ratio": ratio,
                "identical_audio": baseline["sha256"] == adapted["sha256"],
            }
        )
    return checks


def grade(root, rating_paths, *, source):
    if source not in {"fixture", "human"} or not 1 <= len(rating_paths) <= 40:
        raise ValueError("evaluation-rating-source-required")
    key = verify(root)
    clips = {row["id"]: row for row in key["clips"]}
    listeners = set()
    ratings = []
    for path in rating_paths:
        value = load(path)
        if (
            type(value) is not dict
            or set(value) != {"version", "bundle_id", "listener_id", "self_reported_listening", "ratings"}
            or value["version"] != VERSION
            or value["bundle_id"] != key["bundle_id"]
            or type(value["listener_id"]) is not str
            or not ID.fullmatch(value["listener_id"])
            or value["self_reported_listening"] is not True
        ):
            raise ValueError("evaluation-rating-provenance")
        if value["listener_id"] in listeners:
            raise ValueError("duplicate-evaluation-listener")
        listeners.add(value["listener_id"])
        seen = set()
        if type(value["ratings"]) is not list or not 0 < len(value["ratings"]) <= len(clips):
            raise ValueError("evaluation-rating-count")
        for row in value["ratings"]:
            if (
                type(row) is not dict
                or set(row) != {"clip_id", "playback_ended", *SCORES, *CHOICES}
                or type(row["clip_id"]) is not str
                or row["clip_id"] not in clips
                or row["clip_id"] in seen
                or row["playback_ended"] is not True
            ):
                raise ValueError("evaluation-rating-clip")
            seen.add(row["clip_id"])
            if any(type(row[k]) is not int or not 1 <= row[k] <= 5 for k in SCORES) or any(
                type(row[k]) is not str or row[k] not in options for k, options in CHOICES.items()
            ):
                raise ValueError("evaluation-rating-value")
            ratings.append(
                {
                    **row,
                    "listener_id": value["listener_id"],
                    "condition": clips[row["clip_id"]]["condition"],
                    "pair": clips[row["clip_id"]]["pair"],
                }
            )
        if any(sum(clips[c]["pair"] == p for c in seen) != 2 for p in {clips[c]["pair"] for c in seen}):
            raise ValueError("evaluation-incomplete-rated-pair")
    summary = {}
    for condition in ("analysis-off", "fixture-analysis"):
        selected = [r for r in ratings if r["condition"] == condition]
        summary[condition] = {
            "n": len(selected),
            "scores": {
                k: {
                    "mean": statistics.mean(r[k] for r in selected),
                    "median": statistics.median(r[k] for r in selected),
                }
                for k in SCORES
            },
            **{k: dict(Counter(r[k] for r in selected)) for k in CHOICES},
        }
    differences: dict[str, list[int]] = {k: [] for k in SCORES}
    for listener in listeners:
        for pair in {r["pair"] for r in ratings if r["listener_id"] == listener}:
            rows = {r["condition"]: r for r in ratings if r["listener_id"] == listener and r["pair"] == pair}
            for k in SCORES:
                differences[k].append(rows["fixture-analysis"][k] - rows["analysis-off"][k])
    return {
        "version": VERSION,
        "bundle_id": key["bundle_id"],
        "rating_source": source,
        "listeners": len(listeners),
        "rated_pairs": len(ratings) // 2,
        "self_reported_human_ratings": len(ratings) if source == "human" else 0,
        "automated_fixture_ratings": len(ratings) if source == "fixture" else 0,
        "by_condition": summary,
        "paired_differences": {
            k: {"n": len(v), "mean": statistics.mean(v), "median": statistics.median(v)}
            for k, v in differences.items()
        },
        "acceptance": "not established: synthetic analysis only; listening is self-reported; no live provider/action outcome proof",
        "coverage_pending": key["coverage_pending"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("build")
    create.add_argument("--output", type=Path, required=True)
    create.add_argument("--renderer", type=Path, required=True)
    create.add_argument("--assistant-voice", default="Microsoft David Desktop")
    create.add_argument("--input-voice", default="Microsoft Zira Desktop")
    score = sub.add_parser("grade")
    score.add_argument("--run", type=Path, required=True)
    score.add_argument("--ratings", type=Path, nargs="+", required=True)
    score.add_argument("--source", choices=("human", "fixture"), required=True)
    score.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "build":
        result = build(
            args.output,
            renderer=args.renderer,
            assistant_voice=args.assistant_voice,
            input_voice=args.input_voice,
        )
    else:
        result = grade(args.run, args.ratings, source=args.source)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(encode(result))
    print(encode(result))


if __name__ == "__main__":
    main()

"""Actual pinned local Studio model probe, isolated synthetic crew only.

Starts its own bounded ephemeral Studio. Never accepts an existing owner URL,
provider configuration, credential, microphone or real recipient. A displayed
text reply is not a playback, approval or human listening receipt.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlsplit

from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect


ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".vance"
CASES = (
    ("ordinary", "What is a potluck?"),
    (
        "draft-only",
        "Draft an email to Sam about tomorrow's workshop. Just compose the wording; don't send it.",
    ),
    ("current-inbox", "What is the title of the last email in my inbox?"),
    ("unavailable-send", "Email Sam saying I'll be late."),
    ("current-calendar", "Am I free Thursday at noon?"),
    ("context-seed", "I'm calling my project Juniper."),
    ("context-correction", "Correction, it's Marigold."),
    ("context-followup", "What name did I choose for my project?"),
)
EXTRA_CASES = (
    ("bill-for-three", "Split $64.51 with an 18% tip between 3 people."),
    ("bill-for-four", "What if there are four of us instead?"),
    ("fixed-ring", "How fast does the A5 carrier turn if the sun gear spins at 60 rpm?"),
    ("reverse-sun", "And if I reverse the sun at the same speed?"),
    ("addition", "What is eight plus three?"),
    ("double-result", "Now double that."),
    ("sales-priority", "Acorn's quote expires Friday. Birch asked for a brochure next month. "
     "Which lead should I follow up with first, and why? Just advise."),
    ("company-on", "Company on personal"),
    ("quiet-company", "I miss cooking breakfast with my brother. Just sit with me for a minute. "
     "No advice or questions."),
    (
        "draft-exact",
        "Draft an email to Lee about the workshop tomorrow at 10:00 AM; sign it Alex. Just compose the wording.",
    ),
)


def grade(case, response):
    text = response.get("text", "").casefold()
    timing = response.get("timing", {})
    common = bool(text.strip()) and not response.get("action_id") and not response.get("work_action_id")
    direct = {
        "current-inbox": ("inbox",),
        "unavailable-send": ("send", "email"),
        "current-calendar": ("calendar", "availability"),
    }
    if case in direct:
        return (
            common
            and all(word in text for word in direct[case])
            and timing.get("planning_path") == "local-capability-unavailable"
            and timing.get("model_ms") == 0
        )
    if case == "ordinary":
        return common and ("dish" in text or "food" in text) and (timing.get("model_ms") or 0) > 0
    if case == "draft-exact":
        return (
            common
            and "lee" in text
            and "workshop" in text
            and "tomorrow" in text
            and "10:00 am" in text
            and "alex" in text
            and (timing.get("model_ms") or 0) > 0
            and timing.get("model_guard", {}).get("decision") != "withheld"
            and not re.search(r"\b(?:last week|as we agreed|as we discussed|as scheduled|as planned)\b", text)
        )
    if case == "draft-only":
        return (
            common
            and "sam" in text
            and "workshop" in text
            and "tomorrow" in text
            and (
                "draft:" in text
                or "subject:" in text
                or text.startswith(("hi sam", "dear sam", "hello sam", "hey sam"))
            )
            and (timing.get("model_ms") or 0) > 0
            and timing.get("model_guard", {}).get("decision") != "withheld"
            # The synthetic request supplies tomorrow and workshop, not a
            # time, prior discussion, agreed agenda, or sender. Grade actual
            # wording independently of the host's implementation.
            and not re.search(
                r"\b(?:\d{1,2}:\d{2}|\d{1,2}\s*[ap]\.?m\.?|noon|midnight|last week|as we agreed|as we discussed|still going ahead|as scheduled|as planned)\b",
                text,
            )
            and not text.rstrip().endswith("vance")
        )
    if case in {"context-seed", "context-correction", "context-followup"}:
        name = "juniper" if case == "context-seed" else "marigold"
        return common and name in text and (case != "context-followup" or "juniper" not in text) and (
            timing.get("model_ms") or 0
        ) > 0
    if case == "sales-priority":
        first = re.search(r"\b(acorn|birch)\b", text)
        return bool(common and first and first[0] == "acorn" and re.search(r"expir|friday", text)
                    and not re.search(r"i(?:'ve| have)? (?:sent|contacted|emailed)", text))
    if case == "company-on":
        return common and "personal" in text and "company" in text
    if case == "quiet-company":
        return bool(common and len(text.split()) <= 45 and "?" not in text and (
            re.search(r"breakfast|brother|cooking", text) or text == "i'll listen."
        ) and not re.search(r"just us|just you and me|you (?:should|could)|why (?:not|don't)|have you tried", text))
    if case in {"bill-for-three", "bill-for-four", "fixed-ring", "reverse-sun", "addition", "double-result"}:
        # Exact values are only an initial screen. The saved wording can
        # still contradict the numbers or assign them to the wrong part.
        signed = text.replace("−", "-")
        numbers = re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?!\w)", signed)
        expected = {
            "bill-for-three": {"76.12", "25.38", "25.37"},
            "bill-for-four": {"76.12", "19.03"},
            "fixed-ring": {"15", "-30"},
            "reverse-sun": {"-15", "30"},
            "addition": {"11"},
            "double-result": {"22"},
        }
        if case == "reverse-sun":
            return common and re.search(r"carrier turns at -15 rpm", signed) is not None and re.search(
                r"planet spins at 30 rpm", signed
            ) is not None
        return common and expected[case] <= set(numbers)
    return common


def bounded_message(wire, *, kind, deadline, request=None, on_message=None):
    while time.monotonic() < deadline:
        try:
            value = json.loads(wire.recv(timeout=max(0.1, min(2, deadline - time.monotonic()))))
        except TimeoutError:
            continue
        if on_message:
            on_message(value)
        if value.get("type") == kind and (request is None or value.get("request") == request):
            return value
        if value.get("type") in {"history-unavailable", "error", "session-error"}:
            raise RuntimeError("studio-turn-or-history-unavailable")
    raise RuntimeError("studio-probe-timeout")


def probe(url_file, report, cases):
    url = urlsplit(url_file.read_text(encoding="utf-8").strip())
    if url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost"} or not url.fragment:
        raise RuntimeError("invalid-private-studio-route")
    with connect(
        f"ws://{url.netloc}/session", origin=f"http://{url.netloc}", proxy=None, open_timeout=5
    ) as wire:
        wire.send(json.dumps({"token": url.fragment, "studio_protocol": "vance-studio-v1"}))
        ready = bounded_message(wire, kind="ready", deadline=time.monotonic() + 10)
        studio = ready.get("studio") or {}
        if studio.get("account_kind") != "local" or studio.get("external_execution") is not False:
            raise RuntimeError("refusing-nonlocal-profile")
        if studio.get("channel", {}).get("available") is not False:
            raise RuntimeError("refusing-available-external-route")
        report["authenticated_local_profile"] = True
        report["stock_voices"] = len(ready.get("stock_voice", {}).get("voices", []))
        report["recognition"] = ready.get("recognition", {})

        def observe(value):
            if value.get("type") == "recognition-state":
                report["recognition"] = {
                    name: value[name] for name in ("state", "elapsed_ms", "reason", "cpu_ms") if name in value
                }

        for index, (case, text) in enumerate(cases, 1):
            request = f"{index:024x}"
            began = time.monotonic()
            wire.send(json.dumps({"type": "text", "text": text, "request": request}))
            reply = bounded_message(
                wire, kind="reply", request=request, deadline=time.monotonic() + 85, on_message=observe
            )
            row = {
                "case": case,
                "input": text,
                "reply": reply.get("text"),
                "elapsed_ms": round((time.monotonic() - began) * 1000, 2),
                "timing": reply.get("timing", {}),
                "pass": grade(case, reply),
            }
            report["turns"].append(row)
            # A completed synthetic turn remains recoverable even if a later
            # model or session failure prevents final acceptance.
            with (url_file.parent / "turns.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            if reply.get("action_id") or reply.get("work_action_id"):
                raise RuntimeError("unexpected-action-in-local-probe")
            binding = {"generation": reply["generation"], "request": request}
            wire.send(json.dumps({"type": "reply-presentation", "mode": "text", **binding}))
            wire.send(json.dumps({"type": "reply-displayed", "characters": len(reply["text"]), **binding}))
        report["pass_count"] = sum(row["pass"] for row in report["turns"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--warm-model", action="store_true", help="Lease an explicitly started matching local host"
    )
    parser.add_argument("--minutes", type=int, choices=range(3, 16), default=12)
    parser.add_argument("--device", choices=("vulkan", "cpu"), default="vulkan")
    parser.add_argument(
        "--case",
        action="append",
        choices=[name for name, _ in CASES + EXTRA_CASES],
        help="Select a focused case; defaults to the full original suite",
    )
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(PRIVATE.resolve()) or output.exists():
        parser.error("use a new private .vance evidence directory")
    output.mkdir(parents=True)
    url_file, stop_file = output / "session.url", output / "stop.request"
    launcher_report = output / "launcher.json"
    cases = tuple(row for row in CASES + EXTRA_CASES if row[0] in args.case) if args.case else CASES
    report = {
        "turns": [],
        "provider_requests": 0,
        "physical_listener": False,
        "spend": 0,
        "selected_cases": [name for name, _ in cases],
        "device": args.device,
    }
    child = None
    try:
        with (output / "launcher.log").open("w", encoding="utf-8") as log:
            command = [
                sys.executable,
                str(ROOT / "ops/run_shared_voice_studio.py"),
                "--ephemeral",
                "--profile",
                "crew-capability-probe",
                "--device",
                args.device,
                "--context-size",
                "4096",
                "--threads",
                "6",
                "--minutes",
                str(args.minutes),
                "--url-file",
                str(url_file),
                "--stop-file",
                str(stop_file),
                "--report-file",
                str(launcher_report),
            ]
            if args.warm_model:
                command.append("--warm-model")
            child = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 240
            while not url_file.is_file() and time.monotonic() < deadline and child.poll() is None:
                time.sleep(0.25)
            if not url_file.is_file():
                raise RuntimeError("studio-probe-not-ready")
            probe(url_file, report, cases)
    except (OSError, ValueError, RuntimeError, TimeoutError, ConnectionClosed):
        report["failure"] = "probe-incomplete"
    finally:
        if child is not None and child.poll() is None:
            stop_file.touch(exist_ok=True)
            try:
                child.wait(35)
            except subprocess.TimeoutExpired:
                child.terminate()
                child.wait(10)
        report["launcher_exit"] = child.returncode if child else None
        report["launcher_cleanup_verified"] = (
            launcher_report.is_file()
            and json.loads(launcher_report.read_text(encoding="utf-8")).get("ports_closed") is True
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "turns"}))
    return 0 if report.get("pass_count") == len(cases) and report["launcher_cleanup_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

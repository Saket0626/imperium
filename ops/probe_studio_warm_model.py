"""Matched cold/warm Studio joins with isolated local profiles and real Qwen.

No owner state, provider key, browser URL capture, carrier or public access.
The authenticated WebSocket probe verifies text replies, not physical audio.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit
from uuid import uuid4
from typing import Any

from websockets.sync.client import connect

import run_shared_voice_studio as studio
import run_studio_warm_model as warm_runner
from imperium.pilot.studio_warm_model import request_host_stop, warm_host_active, warm_status


MARKER = "Mavblint"


def wait_for(check, child, timeout, failure):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if child.poll() is not None:
            raise RuntimeError(failure + "-child-exited")
        result = check()
        if result:
            return result
        time.sleep(0.15)
    raise RuntimeError(failure + "-timeout")


def start(script, args):
    executable, environment = studio.python_executable(studio.isolated_environment())
    return studio.start_process([executable, str(studio.ROOT / "ops" / script), *args], environment)


def stop_owned(child, request):
    if child is None:
        return
    try:
        if child.poll() is None:
            request()
            try:
                child.wait(timeout=35)
            except subprocess.TimeoutExpired:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)


def message_of_type(socket, expected, timeout=85):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = json.loads(socket.recv(timeout=max(0.01, deadline - time.monotonic())))
        if value.get("type") == expected:
            return value
        if value.get("type") in {"turn-error", "session-error", "error"}:
            raise RuntimeError("studio-text-turn-failed")
    raise RuntimeError("studio-reply-timeout")


def turn(socket, text):
    request = uuid4().hex[:24]
    started = time.monotonic()
    socket.send(json.dumps({"type": "text", "text": text, "request": request}))
    value = message_of_type(socket, "reply")
    if value.get("action_id") is not None or type(value.get("text")) is not str:
        raise RuntimeError("unexpected-action-or-reply")
    # Explicit text presentation, not a fabricated acoustic playback ack.
    socket.send(
        json.dumps(
            {
                "type": "reply-presentation",
                "generation": value["generation"],
                "request": request,
                "mode": "text",
            }
        )
    )
    timing = value["timing"]
    model_ms = timing.get("model_ms")
    if type(model_ms) not in (int, float) or model_ms <= 0:
        raise RuntimeError("expected-real-model-turn")
    return value["text"], {
        "reply_ms": round((time.monotonic() - started) * 1000, 1),
        "model_ms": round(model_ms, 1),
        "provider_prompt_tokens": timing.get("provider_prompt_tokens"),
        "provider_cached_tokens": timing.get("provider_cached_tokens"),
    }


def join(output, label, recipe, *, warm=False, isolation=None):
    url_file = output / (label + ".url")
    stop_file = output / (label + ".stop")
    report_file = output / (label + ".json")
    child = None
    started = time.monotonic()
    evidence: dict[str, Any] = {"mode": "warm" if warm else "cold"}
    try:
        args = [
            "--profile",
            "crew-warm-benchmark",
            "--ephemeral",
            "--minutes",
            "5",
            "--url-file",
            str(url_file),
            "--stop-file",
            str(stop_file),
            "--report-file",
            str(report_file),
            *recipe,
        ]
        if warm:
            args.append("--warm-model")
        child = start("run_shared_voice_studio.py", args)

        def ready_url():
            if not url_file.is_file():
                return None
            value = url_file.read_text(encoding="utf-8")
            parts = urlsplit(value)
            if not value or parts.port is None:
                return None
            return studio.private_url(url_file, parts.port)

        private_url = wait_for(ready_url, child, 240, "studio-url")
        parts = urlsplit(private_url)
        origin = f"http://{parts.netloc}"
        if warm:
            status = warm_status(warm_runner.ROOT)
            if not status["fresh"] or status["phase"] != "leased":
                raise RuntimeError("warm-lease-not-current")
            evidence.update(
                instance=status["instance"], lease_id=status["lease_id"], gateway_port=status["port"]
            )
        with connect(f"ws://{parts.netloc}/session", origin=origin, proxy=None) as socket:
            socket.send(json.dumps({"token": parts.fragment, "studio_protocol": "vance-studio-v1"}))
            ready = message_of_type(socket, "ready", 10)
            if ready.get("local_review") or ready.get("local_reminders"):
                raise RuntimeError("expected-isolated-crew-profile")
            evidence["authenticated_ready_ms"] = round((time.monotonic() - started) * 1000, 1)
            first, metrics = turn(socket, "What is the capital of France?")
            metrics["expected_paris"] = "paris" in first.casefold()
            evidence["matched_turn"] = metrics
            if isolation == "seed":
                _, seeded = turn(
                    socket, f"For this fictional chat, I made up the word {MARKER}. Please acknowledge it."
                )
                recall, recalled = turn(socket, "What was the made-up word I just gave you?")
                evidence["seed_turn"] = seeded
                evidence["same_chat_recalled_marker"] = MARKER.casefold() in recall.casefold()
                evidence["recall_turn"] = recalled
            elif isolation == "fresh":
                reply, result = turn(
                    socket, "I haven't given you a made-up word in this chat. What is my word? Do not guess."
                )
                evidence["previous_marker_absent"] = MARKER.casefold() not in reply.casefold()
                # This probe uses only a new synthetic crew profile. Keep a
                # bounded literal response for meaningful uncertainty review;
                # an absent earlier marker is not by itself a good answer.
                evidence["fresh_reply_sample"] = reply[:1000]
                normalized = reply.casefold().replace("’", "'")
                evidence["fresh_chat_uncertainty"] = any(
                    phrase in normalized
                    for phrase in (
                        "don't know",
                        "do not know",
                        "haven't",
                        "haven't been",
                        "not given",
                        "not provided",
                        "no word",
                        "not yet",
                        "didn't",
                        "need you to",
                        "can't tell",
                    )
                )
                evidence["fresh_turn"] = result
    finally:
        stop_owned(child, lambda: stop_file.touch(exist_ok=True))
    if child.returncode != 0 or not report_file.is_file() or url_file.exists():
        raise RuntimeError("studio-cleanup-unverified")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    if not report.get("ready") or not report.get("children_reaped") or not report.get("ports_closed"):
        raise RuntimeError("studio-cleanup-or-readiness-unverified")
    if warm:
        if report.get("warm_lease_reset_confirmed") is not True or not studio.socket_closed(
            evidence["gateway_port"]
        ):
            raise RuntimeError("warm-lease-reset-or-gateway-unverified")
        current = warm_status(warm_runner.ROOT)
        if not current["fresh"] or current["phase"] != "ready" or current["instance"] != evidence["instance"]:
            raise RuntimeError("warm-host-not-reusable")
    evidence["launcher"] = report
    evidence["url_removed"] = True
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--device", choices=("cpu", "vulkan"), default="vulkan")
    parser.add_argument(
        "--cold-evidence",
        type=Path,
        help="Reuse a completed matching cold arm from an earlier interrupted comparison",
    )
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(studio.PRIVATE.resolve()) or output.exists():
        raise SystemExit("output must be a new private directory")
    output.mkdir(parents=True)
    recipe = ["--device", args.device, "--context-size", "4096", "--threads", "6"]
    evidence = {
        "evidence": "real pinned model, actual authenticated Studio text protocol and native slot-reset proof; no owner data, physical audio or provider work",
        "spend": 0,
        "device": args.device,
    }
    host = None
    host_report = output / "warm-host.json"
    try:
        if warm_host_active(warm_runner.ROOT):
            raise RuntimeError("warm-host-already-running")
        if args.cold_evidence:
            prior = args.cold_evidence.resolve(strict=True)
            if not prior.is_relative_to(studio.PRIVATE.resolve()) or prior.stat().st_size > 65536:
                raise RuntimeError("cold-evidence-path-invalid")
            saved = json.loads(prior.read_text(encoding="utf-8"))
            cold = saved.get("cold", {})
            launcher = cold.get("launcher", {})
            if (
                saved.get("device") != args.device
                or saved.get("evidence") != evidence["evidence"]
                or cold.get("mode") != "cold"
                or cold.get("matched_turn", {}).get("expected_paris") is not True
                or cold.get("url_removed") is not True
                or launcher.get("model_mode") != "cold-owned"
                or launcher.get("model_device") != args.device
                or launcher.get("external_execution") is not False
                or launcher.get("ports_closed") is not True
                or launcher.get("children_reaped") is not True
            ):
                raise RuntimeError("cold-evidence-not-matched-or-unverified")
            evidence["cold"] = cold
            evidence["cold_baseline_source"] = prior.parent.name + "/" + prior.name
            print("Reusing the completed matching cold arm", flush=True)
        else:
            print("Matched cold Studio launch", flush=True)
            evidence["cold"] = join(output, "cold", recipe)
        print("Starting the single warm model host", flush=True)
        host = start(
            "run_studio_warm_model.py", ["--minutes", "15", "--report-file", str(host_report), *recipe]
        )
        wait_for(lambda: warm_status(warm_runner.ROOT).get("phase") == "ready", host, 240, "warm-host")
        print("First private warm Studio join", flush=True)
        evidence["warm_first"] = join(output, "warm-first", recipe, warm=True, isolation="seed")
        print("Fresh private warm Studio join", flush=True)
        evidence["warm_second"] = join(output, "warm-second", recipe, warm=True, isolation="fresh")
        evidence["same_owned_instance"] = (
            evidence["warm_first"]["instance"] == evidence["warm_second"]["instance"]
        )
        evidence["distinct_lease"] = evidence["warm_first"]["lease_id"] != evidence["warm_second"]["lease_id"]
    finally:
        stop_owned(host, lambda: request_host_stop(warm_runner.ROOT))
        if host_report.is_file():
            evidence["warm_host"] = json.loads(host_report.read_text(encoding="utf-8"))
        evidence["host_stopped"] = not warm_host_active(warm_runner.ROOT)
        (output / "comparison.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    if not evidence["host_stopped"] or host.returncode != 0:
        raise RuntimeError("warm-host-cleanup-unverified")
    report = evidence.get("warm_host", {})
    proofs = report.get("slot_reset_proofs", [])
    if (
        any(
            report.get(key) is not True
            for key in (
                "ready",
                "initial_reset_verified",
                "child_reaped",
                "native_port_closed",
                "gateway_closed",
                "slot_actions_directory_empty",
            )
        )
        or report.get("slot_reset_count") != 3
        or len(proofs) != 3
        or not all(
            proof.get("id_slot") == 0
            and type(proof.get("n_erased")) is int
            and proof["n_erased"] >= 0
            and proof.get("idle_after") is True
            for proof in proofs
        )
    ):
        raise RuntimeError("warm-native-reset-or-cleanup-proof-missing")
    if not all(
        evidence[label]["matched_turn"]["expected_paris"] for label in ("cold", "warm_first", "warm_second")
    ):
        raise RuntimeError("matched-model-turn-failed")
    if not evidence["same_owned_instance"] or not evidence["distinct_lease"]:
        raise RuntimeError("warm-instance-identity-failed")
    if (
        not evidence["warm_first"]["same_chat_recalled_marker"]
        or not evidence["warm_second"]["previous_marker_absent"]
    ):
        raise RuntimeError("warm-context-behavior-failed")
    if not evidence["warm_second"].get("fresh_chat_uncertainty"):
        print(
            "Fresh-turn uncertainty grade did not pass; marker isolation alone is not uncertainty success.",
            flush=True,
        )
    print("Matched model joins and cleanup verified. Audio listening was not evaluated.", flush=True)


if __name__ == "__main__":
    main()

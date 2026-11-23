"""Compare the local receive boundary of a signed Calendar voice replay on CPU and Vulkan."""

import argparse
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from statistics import median
from typing import Any

from benchmark_model_restart import PRIVATE, owned_model, slot_request
from benchmark_post_approval import comparable_recipe, load_seed
from benchmark_voice_replies import ObservedReasoner
from imperium.pilot.contracts import ProviderError
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.reasoning import Cancellation, ChatReasoner, INSTRUCTION_VERSION
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_phone_work_conversation import _INPUTS, contract, grade_openings, report, trial
from test_pilot_bandwidth_voice import BandwidthVoiceTests


def prime_voice(chat):
    fixture = BandwidthVoiceTests()
    fixture.setUp()
    try:
        fixture.calendar_fixture()
        fixture.pilot.reasoner = chat
        voice = LocalVoiceSession(fixture.pilot, "owner")
        try:
            greeting = "Hello Vance."
            reply = voice.generate(greeting, *voice.begin(greeting))
            assert reply["text"] and reply["action_id"] is None
            assert not fixture.actions() and not fixture.payloads
        finally:
            voice.close()
    finally:
        fixture.doCleanups()


def replay(output, case, seed, recognition, synthesize, inputs):
    runtime, snapshot, slot = seed
    with owned_model(output, snapshot.parent, case, runtime=runtime) as (config, port, key, _):
        status, receipt = slot_request(port, key, "restore")
        assert status == 200 and receipt["n_restored"] == slot["tokens"]
        case["readiness"] = synthetic_probe(config, key, Cancellation())
        assert case["readiness"]["cached_tokens"] > 0
        reason = config["reasoning"]
        chat = ChatReasoner(
            reason["endpoint"],
            reason["model"],
            api_key=key,
            timeout=reason.get("timeout_seconds", 60),
            max_tokens=reason.get("max_tokens", 384),
            system_message_mode=reason.get("system_message_mode", "separate"),
            local_thinking=reason.get("local_thinking"),
        )
        observed = ObservedReasoner(chat, stage_metrics=True)
        case["model"] = observed.observations
        try:
            prime_voice(chat)
            result = trial(recognition, synthesize, inputs, None, progress_audio_ms=1400, reasoner=observed)
            case["work"] = contract(result)
            case["call"] = report(result)
            case["receive"] = grade_openings(recognition, result)
            assert case["work"]["verified"] and case["work"]["writes_to_fixture"] == 1
            assert result["clear_submissions"] == 2
            assert len(observed.observations) == 2 and all(
                row["state"] == "completed" for row in observed.observations
            )
            for reply in ("replacement-review", "work-progress", "clock-during-work", "verified-status"):
                assert case["receive"][reply]["verified"], reply
            case["passed"] = True
        finally:
            chat.close()


def timing_summary(cases):
    grouped: dict[str, dict[str, list[float]]] = {}
    for case in cases:
        if "receive" not in case:
            continue
        device = grouped.setdefault(case["device"], {})
        for label, opening in case["receive"].items():
            if opening.get("verified"):
                device.setdefault(label, []).append(opening["first_word_packet_ms"])
    return {
        device: {
            label: {
                "n": len(samples),
                "median_ms": median(samples),
                "p95_ms": sorted(samples)[ceil(0.95 * len(samples)) - 1],
            }
            for label, samples in labels.items()
        }
        for device, labels in grouped.items()
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory directly inside .vance")
    parser.add_argument("--cpu-seed", type=Path, required=True)
    parser.add_argument("--vulkan-seed", type=Path, required=True)
    parser.add_argument("--vosk", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.parent != PRIVATE:
        parser.error("Use a new directory directly inside .vance")
    seeds = {
        "cpu": load_seed(args.cpu_seed, vulkan=False),
        "vulkan": load_seed(args.vulkan_seed, vulkan=True),
    }
    if comparable_recipe(seeds["cpu"][0]) != comparable_recipe(seeds["vulkan"][0]):
        parser.error("The two seeds must use the same model, launcher, catalog and inference settings")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    recognition = Model(str(args.vosk))
    output.mkdir()
    cases: list[dict[str, Any]] = []
    run: dict[str, Any] = {
        "cases": cases,
        "instructions": INSTRUCTION_VERSION,
        "live_provider_requests": 0,
        "spent_usd": 0,
    }
    with WindowsPhoneSynthesizer(trim_trailing_padding=True) as synthesize:
        synthesize.prepare()
        inputs = {
            tag: synthesize(
                {"text": text, "voice": {"voice_id": "sapi:Microsoft Zira Desktop"}}, Cancellation()
            )
            for tag, text in _INPUTS.items()
        }
        run["input_sha256"] = [sha256(audio).hexdigest() for audio in inputs.values()]
        for index, device in enumerate(("cpu", "vulkan", "vulkan", "cpu"), 1):
            case = {"name": f"{index}-{device}", "device": device, "prefill_threads": None}
            cases.append(case)
            try:
                replay(output, case, seeds[device], recognition, synthesize, inputs)
            except (AssertionError, OSError, ProviderError, RuntimeError, ValueError) as error:
                case["error"] = type(error).__name__
                case["failure"] = error.code if isinstance(error, ProviderError) else str(error)
            finally:
                run["receive_summary"] = timing_summary(cases)
                (output / "report.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
            print(f"{case['name']}: {'passed' if case.get('passed') else case['error']}", flush=True)
    if any(not case.get("passed") or not case.get("port_closed") for case in cases):
        raise SystemExit(1)
    assert all(case["work"]["event"] == cases[0]["work"]["event"] for case in cases)
    assert all(case["work"]["follow_up"] == cases[0]["work"]["follow_up"] for case in cases)


if __name__ == "__main__":
    main()

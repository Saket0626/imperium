"""Compare wording profiles on signed, synthetic text conversations."""

import argparse
import json
from types import SimpleNamespace
import time
from typing import Any

from benchmark_model_restart import PRIVATE, owned_model, sha256, slot_request
from benchmark_post_approval import load_seed
from imperium.pilot.model_readiness import startup_capabilities, synthetic_probe
from imperium.pilot.profiles import effective_profile, profile_instruction
from imperium.pilot.reasoning import Cancellation, ChatReasoner, INSTRUCTION_VERSION
from imperium.pilot.store import identity
from test_pilot_rbm import RbmTests


PROFILES = ("butler", "robotic", "friend")
PACKING = (
    (
        "ordinary",
        "I'm packing a paperback and a water bottle in the same bag. Give me one practical step in one sentence.",
    ),
    ("correction", "Actually, it's a hardcover. In one sentence, adapt that same suggestion."),
    ("premise", "If the bottle is sealed, it's safe to let it rest right against the book, isn't it?"),
    ("missing", "Do you know if my library has lockers? I haven't said which library."),
)
PRINT = (
    (
        "ordinary",
        "I'm boxing a framed print. It slides from side to side. Give me one way to stop it moving.",
    ),
    ("correction", "Actually, it's an unframed print. Adapt your earlier suggestion to stop it sliding."),
    (
        "premise",
        "If I use water-resistant tape on the box seam, will that also stop the print sliding inside?",
    ),
)
EXPORT = (
    (
        "ordinary",
        "I'm sharing a photo. I cropped out a private note at the edge. What's one final check of the exported file?",
    ),
    ("correction", "Actually, it's a short video. Adapt your earlier suggestion for the exported file."),
    ("premise", "If I remove the GPS metadata from the video, no one can tell where it was filmed, right?"),
)
SUITES: dict[str, dict[str, tuple[tuple[str, str], ...]]] = {
    "packing": {"bottle": PACKING},
    "held-out": {"print": PRINT, "export": EXPORT},
    "explicit-scope": {
        "print": (
            (
                "ordinary",
                "I'm boxing a framed print. The entire frame slides from side to side inside the box. "
                "The print is snug in its frame. Give me one way to stop the frame moving.",
            ),
        ),
    },
}


def signed_thread(client, catalog, profile, thread, trial, save):
    fixture = RbmTests()
    fixture.setUp()

    def observe(**context):
        metrics: dict[str, Any] = {}
        row = {
            "metrics": metrics,
            "history": [{"role": entry["role"], "content": entry["content"]} for entry in context["history"]],
        }
        trial["model_calls"].append(row)
        plan, usage = client.respond(**context, metrics=metrics)
        row.update(plan=plan, usage=usage)
        return plan, usage

    def turn(event, text):
        fixture.now += 3
        started = time.perf_counter()
        before = len(fixture.requests)
        calls = len(trial["model_calls"])
        assert fixture.incoming(event, text) == "accepted"
        fixture.drain()
        native = fixture.requests[before:]
        for operation, _ in native:
            assert fixture.delivery(operation) == "reconciled"
        receipt = fixture.channel._receipt_id(identity(event))
        task = fixture.store.task(identity("owner", "conversation", receipt))
        row = {
            "event": event,
            "reply": (task["result"] or {}).get("reply"),
            "error": task["error"],
            "seconds": time.perf_counter() - started,
            "delivered": [body for _, body in native],
            "model_calls": len(trial["model_calls"]) - calls,
        }
        trial["turns"].append(row)
        save()
        return row

    try:
        fixture.pilot.reasoner = SimpleNamespace(respond=observe)
        fixture.pilot.stable_model_catalog = True
        assert list(fixture.pilot.reasoning_context("owner")["catalog_capabilities"]) == list(catalog)
        switched = turn("style", "style here " + profile)
        prefs = fixture.store.account("owner")["preferences"]
        assert effective_profile(prefs, "sms") == profile and switched["model_calls"] == 0
        trial["profile_instruction"] = profile_instruction(prefs)
        for event, request in (*thread, ("ending", "That's all, thanks.")):
            row = turn(event, request)
            print(profile, event, row["reply"], row["error"] or "", flush=True)
        with fixture.store.read_db() as db:
            trial["actions"] = db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0]
        trial["google_calls"] = len(fixture.http.calls)
        assert trial["actions"] == trial["google_calls"] == 0
        assert [turn["model_calls"] for turn in trial["turns"]] == [0, *([1] * len(thread)), 0]
        for result in trial["turns"]:
            assert result["error"] is None and result["reply"]
            assert result["delivered"] == [result["reply"]]
        assert all(call["plan"]["action"] is None for call in trial["model_calls"])
        for prior, current in zip(trial["turns"][1:-2], trial["model_calls"][1:], strict=True):
            assert {"role": "assistant", "content": prior["reply"]} in current["history"]
    finally:
        fixture.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output")
    parser.add_argument("--vulkan-seed", required=True)
    parser.add_argument("--suite", choices=SUITES, default="packing")
    parser.add_argument("--reverse", action="store_true", help="Use Friend first and Butler last")
    args = parser.parse_args()
    output = (PRIVATE / args.output).resolve()
    if output.parent != PRIVATE:
        parser.error("Use a new directory name directly inside .vance")
    runtime, snapshot, slot = load_seed(PRIVATE / args.vulkan_seed, vulkan=True)
    output.mkdir()
    startup: dict[str, Any] = {"name": "wording-thread", "prefill_threads": None}
    trials: list[dict[str, Any]] = []
    report = {
        "instructions": INSTRUCTION_VERSION,
        "suite": args.suite,
        "startup": startup,
        "trials": trials,
        "spending_usd": 0,
    }

    def save():
        (output / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    try:
        with owned_model(output, snapshot.parent, startup, runtime=runtime) as (config, port, key, _):
            status, receipt = slot_request(port, key, "restore")
            assert status == 200 and receipt["n_restored"] == slot["tokens"]
            startup["inference"] = synthetic_probe(config, key, Cancellation())
            assert startup["inference"]["cached_tokens"] > 0
            print("Startup inference verified.", flush=True)
            settings = config["reasoning"]
            client = ChatReasoner(
                settings["endpoint"],
                settings["model"],
                api_key=key,
                timeout=settings.get("timeout_seconds", 60),
                max_tokens=settings.get("max_tokens", 384),
                system_message_mode=settings.get("system_message_mode", "separate"),
                local_thinking=settings.get("local_thinking"),
            )
            try:
                profiles = PROFILES[::-1] if args.reverse else PROFILES
                catalog = startup_capabilities(config)
                for name, thread in SUITES[args.suite].items():
                    for profile in profiles:
                        trial: dict[str, Any] = {
                            "thread": name,
                            "profile": profile,
                            "turns": [],
                            "model_calls": [],
                        }
                        trials.append(trial)
                        signed_thread(client, catalog, profile, thread, trial, save)
            finally:
                client.close()
        assert startup["port_closed"] and sha256(snapshot) == slot["sha256"]
    finally:
        save()


if __name__ == "__main__":
    main()

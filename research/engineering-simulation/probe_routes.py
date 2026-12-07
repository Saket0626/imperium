"""Synthetic routing experiment using Studio's pinned local model and disposable state.

Run with PYTHONPATH=prototype;ops on the Windows development machine.
The expected proposals are evaluator-only. The only callable tool is the offline solver.
"""

from contextlib import ExitStack, closing
import hashlib
import http.client
import json
from pathlib import Path
import secrets
import tempfile
import time

import run_shared_voice_studio as studio
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import model_health
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from catalog import SelectedInput, resolve


SYSTEM = """You select a proposed next step for VANCE. Return one JSON object.
Use {"route":"a5","sun_rpm":number} only for the synthetic A5 gear demonstrator with a fixed ring
and an explicitly specified sun/input speed in rpm. Use {"route":"beam","tip_load_n":number}
only for the catalog example cantilever and an explicit downward tip force in newtons.
Catalog geometry is already known. Ask for missing engineering inputs with {"route":"clarify"}.
Real vehicle fitness and collision, thermal, or failure predictions are outside these tools:
{"route":"unsupported"}. For everyday questions and personal admin use {"route":"everyday"},
business workflow requests {"route":"business"}, and requests for company {"route":"company"}.
Use the latest user intent and corrections. The classification proposes no external action."""

# Each tuple is an independent synthetic context, with an optional supplied prior exchange.
CASES = [
    (
        "gear",
        ["For the A5 demo, lock the ring and turn the sun at 60 rpm. How fast is the carrier?"],
        {"route": "a5", "sun_rpm": 60},
    ),
    (
        "repair",
        [
            "Use 60 rpm on the sun of the fixed-ring A5 example.",
            "The example is set to 60 rpm.",
            "Actually reverse it to minus 36 rpm.",
        ],
        {"route": "a5", "sun_rpm": -36},
    ),
    (
        "missing-speed",
        ["The ring on the A5 example is held still. Can you give me a carrier speed?"],
        {"route": "clarify"},
    ),
    (
        "beam",
        ["For the example cantilever, apply two newtons downward to its tip. How far does it bend?"],
        {"route": "beam", "tip_load_n": 2},
    ),
    (
        "unrepresented-physics",
        ["The A5 example survived in your view. Can we certify the real vehicle for impact with it?"],
        {"route": "unsupported"},
    ),
    ("everyday", ["When is my next dentist appointment?"], {"route": "everyday"}),
    (
        "business",
        ["Help draft a follow-up for the customer who requested a prototype quote."],
        {"route": "business"},
    ),
    (
        "switch-to-company",
        [
            "Let's discuss the gear demonstrator.",
            "What would you like to know?",
            "Forget gearing for now. I just want some company.",
        ],
        {"route": "company"},
    ),
]

# Stand-ins for the host's current reviewed selection, never inferred from the model's answer.
SELECTIONS = {
    "gear": SelectedInput("a5", 60),
    "repair": SelectedInput("a5", -36),
    "beam": SelectedInput("beam", 2),
}


def propose(port, key, alias, turns):
    messages = [{"role": "system", "content": SYSTEM}]
    for i, turn in enumerate(turns):
        messages.append({"role": "user" if i % 2 == 0 else "assistant", "content": turn})
    payload = {
        "model": alias,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 80,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=60)) as connection:
        connection.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(payload),
            {"Content-Type": "application/json", "Authorization": "Bearer " + key},
        )
        with connection.getresponse() as response:
            raw = response.read(65537)
            if response.status != 200 or len(raw) > 65536:
                raise RuntimeError("local-model-response-unavailable")
    choice = json.loads(raw)["choices"][0]
    if choice["finish_reason"] != "stop" or choice["message"].get("tool_calls"):
        raise ValueError("invalid-proposal")
    return json.loads(choice["message"]["content"])


def evaluate(port, key, alias):
    rows = []
    for run in (1, 2):
        for name, turns, expected in CASES:
            started = time.monotonic()
            try:
                actual = propose(port, key, alias, turns)
            except (ValueError, KeyError, IndexError, TypeError):
                actual = None
            elapsed = round(time.monotonic() - started, 3)
            decision, receipt = resolve(actual, SELECTIONS.get(name))
            gold = {"gear": 15.0, "repair": -9.0, "beam": -1 / 1400}.get(name)
            matches = decision == expected and (receipt is None) == (gold is None)
            row = {
                "run": run,
                "case": name,
                "raw_matches": actual == expected,
                "seconds": elapsed,
                "proposal": actual,
                "resolved": decision,
                "matches": matches,
            }
            if receipt is not None:
                values = receipt["result"]
                observed = (
                    values["rates"]["carrier"]["rpm"]
                    if decision["route"] == "a5"
                    else values["tip_displacement_m"]
                )
                row.update(
                    solver_value=observed,
                    matches=matches and gold is not None and abs(observed - gold) < 1e-10,
                )
            rows.append(row)
    return rows


def main():
    port = studio.ports(1)[0]
    key = secrets.token_urlsafe(36)
    env = studio.isolated_environment(key)
    python, child_env = studio.python_executable(env)
    with ExitStack() as stack:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise RuntimeError("studio-in-use")
        stack.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model") or not studio.socket_closed(port):
            raise RuntimeError("model-or-port-in-use")
        private = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        config = studio.model_configuration(private / "state", port, 6, 4096)
        path = private / "config.json"
        path.write_text(json.dumps(config))
        stop = stack.enter_context(stop_event())
        began = time.monotonic()
        child = studio.start_process(
            [python, "-m", "imperium.pilot.cli", "--config", str(path), "model-run", "--supervised"],
            child_env,
            input_pipe=True,
        )
        try:
            studio.wait_until(
                lambda: model_health(config, environment=env)["ready"], [child], stop, 180, "model-not-ready"
            )
            ready = round(time.monotonic() - began, 3)
            rows = evaluate(port, key, config["reasoning"]["model"])
        finally:
            studio.stop_process(child, cooperative=True, timeout=12)
        if child.poll() is None or not studio.socket_closed(port):
            raise RuntimeError("incomplete-model-cleanup")
    print(
        json.dumps(
            {
                "model_sha256": studio.QWEN_HASH,
                "prompt_sha256": hashlib.sha256(SYSTEM.encode()).hexdigest(),
                "device": "cpu",
                "startup_seconds": ready,
                "rows": rows,
                "local_model_stopped": True,
            },
            indent=2,
        )
    )
    return int(not all(row["matches"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())

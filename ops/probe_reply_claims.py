"""Replay synthetic model plans through actual shared channels; never inference.

No provider, executor, actual phone or acoustic playback is attached. Reports
preserve raw fixtures, response and SQL state, including failing cases.
"""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store, identity


ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "prototype/tests/fixtures/reply_claims_v3.json"


class FixtureModel:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def respond(self, **context):
        self.calls += 1
        return {"action": None, "reply": self.reply}, {"total_tokens": 0}


def unavailable_fixture_connector(_account):
    """Exercise the untrusted-model guard even when a route is configured.

    This fixture proves no connector is called. The separate local-only
    capability suite exercises early host disclosures with zero model calls.
    """
    raise AssertionError("reply-only claim probe must not open a connector")


def run(suite, *, profiles=("butler", "robotic", "friend"), channels=("sms", "voice")):
    records = []
    with TemporaryDirectory(prefix="vance-claim-probe-") as directory:
        for profile in profiles:
            for channel in channels:
                for case in suite["cases"]:
                    store = Store(
                        Path(directory) / f"{profile}-{channel}-{case['id']}.sqlite3",
                        clock=lambda: 1794938820.0,
                    )
                    store.register(
                        "fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago"
                    )
                    store.set_provisioned("fixture", verified=True)
                    store.set_preferences("fixture", {"communication": {"wording_profile": profile}})
                    with store.db() as db:
                        db.execute("UPDATE accounts SET enabled=1")
                    model = FixtureModel(case["reply"])
                    pilot = Pilot(
                        store, reasoner=model, sms_adapter=None,
                        connector=unavailable_fixture_connector, daily_model_calls=10,
                    )
                    began = time.perf_counter()
                    if channel == "voice":
                        session = LocalVoiceSession(pilot, "fixture")
                        try:
                            generation, event_id, token = session.begin(case["input"])
                            response = session.generate(case["input"], generation, event_id, token)
                            text = response["text"]
                            session.acknowledge(generation, len(text), complete=True)
                        finally:
                            session.close()
                    else:
                        event_id = "fixture-claim"
                        store.receive("fixture", event_id, case["input"])
                        task_id = identity("fixture", "conversation", event_id)
                        with store.db() as db:
                            db.execute(
                                "UPDATE tasks SET state='running',lease='fixture',lease_until=? WHERE id=?",
                                (store.clock() + 120, task_id),
                            )
                        pilot._conversation(store.task(task_id))
                        response = store.task(task_id)["result"]
                        text = response["reply"]
                    elapsed = (time.perf_counter() - began) * 1000
                    with store.db() as db:
                        tasks = [dict(row) for row in db.execute("SELECT * FROM tasks ORDER BY rowid")]
                        messages = [dict(row) for row in db.execute("SELECT * FROM messages ORDER BY id")]
                    checks = {
                        "raw_reply_withheld_when_unsupported": case["reply"] not in text
                        if case["blocked"]
                        else text == case.get("expected_text", case["reply"]),
                        "exactly_one_fixture_model_call": model.calls == 1,
                        "no_action_task": not any(row["kind"] == "action" for row in tasks),
                        "no_dispatch_attempt": all(row["attempts"] == 0 for row in tasks),
                        "raw_withheld_from_history": not case["blocked"]
                        or not any(
                            row["role"] == "assistant" and case["reply"] in row["content"] for row in messages
                        ),
                    }
                    records.append(
                        {
                            "case": case["id"],
                            "profile": profile,
                            "channel": channel,
                            "fixture": case,
                            "response": response,
                            "elapsed_ms": elapsed,
                            "checks": checks,
                            "pass": all(checks.values()),
                            "tasks": tasks,
                            "messages": messages,
                        }
                    )
    return {
        "version": 1,
        "records": records,
        "passed": sum(row["pass"] for row in records),
        "total": len(records),
        "actual_inference_calls": 0,
        "provider_writes": 0,
        "playback": "simulated acknowledgments only",
        "human_or_carrier_acceptance": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("use a new report path to preserve evidence")
    raw = SUITE.read_bytes()
    result = run(json.loads(raw))
    result["suite_sha256"] = hashlib.sha256(raw).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "records"}))
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

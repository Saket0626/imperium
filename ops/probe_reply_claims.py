"""Replay synthetic model plans through actual shared channels; never inference.

No provider, executor, actual phone or acoustic playback is attached. Reports
preserve raw fixtures, response and SQL state, including failing cases.
"""

import argparse
from copy import copy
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


def fixture_store(path, profile):
    """The original full bootstrap, shared by legacy and template strategies."""
    store = Store(path, clock=lambda: 1794938820.0)
    store.register("fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
    store.set_provisioned("fixture", verified=True)
    store.set_preferences("fixture", {"communication": {"wording_profile": profile}})
    with store.db() as db:
        db.execute("UPDATE accounts SET enabled=1")
    return store


class FixtureTemplate:
    """Immutable snapshot of one genuinely initialized disposable profile.

    The reply corpus is not a schema migration test. Each case still gets a
    fresh independent SQLite file, with no connection, WAL, work or mutable
    state shared with any other case. This is not a general Store constructor.
    """

    def __init__(self, path, profile):
        self.store = fixture_store(path, profile)
        self.profile = profile
        # A future Store with additional mutable instance state must use its
        # proper fresh constructor rather than guessing how to clone it.
        self.supported = set(vars(self.store)) == {"path", "clock", "_db_timeout"}
        if not self.supported:
            return
        with self.store.db() as db:
            if (
                db.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal"
                or db.execute("PRAGMA quick_check").fetchall()[0][0] != "ok"
                or db.execute("PRAGMA foreign_key_check").fetchone() is not None
                or db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] != 1
                or any(
                    db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None
                    for table in ("tasks", "messages", "receipts", "schedules", "usage")
                )
            ):
                raise AssertionError("fixture-template-not-pristine")
            if tuple(db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()) != (0, 0, 0):
                raise AssertionError("fixture-template-checkpoint-unverified")
        # Only a fully closed, checkpointed main database is copied. A live
        # reader or nonempty journal would make this snapshot inappropriate.
        wal = Path(str(path) + "-wal")
        if wal.exists() and wal.stat().st_size:
            raise AssertionError("fixture-template-wal-not-empty")
        self.snapshot = path.read_bytes()
        self.sha256 = hashlib.sha256(self.snapshot).hexdigest()

    def fresh_case(self, path):
        if not self.supported:
            return fixture_store(path, self.profile), "fresh-fallback"
        with path.open("xb") as destination:
            if destination.write(self.snapshot) != len(self.snapshot):
                raise OSError("fixture-template-short-copy")
        # Each case is independent and gets the exact bootstrap bytes before
        # any model, Pilot, receipt, session or task is constructed.
        if path.read_bytes() != self.snapshot:
            raise AssertionError("fixture-template-copy-mismatch")
        store = copy(self.store)
        if store is self.store or set(vars(store)) != {"path", "clock", "_db_timeout"}:
            raise AssertionError("fixture-template-store-clone-unsupported")
        store.path = str(path)
        return store, "template"


def run(suite, *, profiles=("butler", "robotic", "friend"), channels=("sms", "voice"), bootstrap="template"):
    if bootstrap not in {"fresh", "template"}:
        raise ValueError("invalid-fixture-bootstrap")
    started = time.perf_counter()
    template_records = []
    records = []
    with TemporaryDirectory(prefix="vance-claim-probe-") as directory:
        for profile in profiles:
            template = None
            if bootstrap == "template":
                began = time.perf_counter()
                template = FixtureTemplate(Path(directory) / f"fixture-template-{profile}.sqlite3", profile)
                template_records.append(
                    {
                        "profile": profile,
                        "supported": template.supported,
                        "snapshot_sha256": template.sha256 if template.supported else None,
                        "elapsed_ms": (time.perf_counter() - began) * 1000,
                    }
                )
            for channel in channels:
                for case in suite["cases"]:
                    began = time.perf_counter()
                    path = Path(directory) / f"{profile}-{channel}-{case['id']}.sqlite3"
                    if template is None:
                        store, method = fixture_store(path, profile), "fresh"
                    else:
                        store, method = template.fresh_case(path)
                    bootstrap_ms = (time.perf_counter() - began) * 1000
                    model = FixtureModel(case["reply"])
                    pilot = Pilot(
                        store,
                        reasoner=model,
                        sms_adapter=None,
                        connector=unavailable_fixture_connector,
                        daily_model_calls=10,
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
                            "bootstrap_ms": bootstrap_ms,
                            "bootstrap_mode": method,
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
        "bootstrap_requested": bootstrap,
        "template_initializations": template_records,
        "wall_ms": (time.perf_counter() - started) * 1000,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap", choices=("fresh", "template"), default="template")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("use a new report path to preserve evidence")
    raw = SUITE.read_bytes()
    result = run(json.loads(raw), bootstrap=args.bootstrap)
    result["suite_sha256"] = hashlib.sha256(raw).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "records"}))
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

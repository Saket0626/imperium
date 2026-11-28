"""Disposable multi-owner signed intake/serial durable-worker rehearsal.

This verifies the existing pilot's local queue and tenant routing with synthetic
identities and a scripted model, not carrier, native model or deployment scale.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
from statistics import median
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

from twilio.request_validator import RequestValidator

from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
from imperium.text_channel import TwilioTextAdapter


NOW = 1795824000.0


def prompt(index, turn):
    return f"Help me think about a quiet garden. Fictional marker TENANT{index:03d}-TURN{turn:03d}."


def reply(text):
    return "A quiet garden can be a restful place. " + re.search(r"TENANT[0-9]{3}-TURN[0-9]{3}", text)[0]


def timings(values):
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "median_ms": round(median(ordered), 3),
        "p95_ms": round(ordered[max(0, (95 * len(ordered) + 99) // 100 - 1)], 3),
        "max_ms": round(ordered[-1], 3),
    }


class ScriptedReasoner:
    def __init__(self):
        self.calls = []

    def respond(self, **context):
        history = context["history"]
        marker = re.search(r"TENANT([0-9]{3})-TURN([0-9]{3})", history[-1]["content"])
        assert marker and history[-1]["role"] == "user"
        index, turn = map(int, marker.groups())
        text = json.dumps(history)
        assert set(re.findall(r"TENANT([0-9]{3})", text)) == {f"{index:03d}"}
        for earlier in range(turn):
            assert prompt(index, earlier) in text
            assert reply(prompt(index, earlier)) in text
        assert not any(prompt(index, future) in text for future in range(turn + 1, 8))
        self.calls.append((index, turn))
        return {"reply": reply(history[-1]["content"]), "action": None}, {"total_tokens": 5}


def rehearse(owners, turns, workers):
    if not (2 <= owners <= 40 and 1 <= turns <= 7 and 1 <= workers <= 8):
        raise ValueError("bounded disposable fixture dimensions")
    with TemporaryDirectory(prefix="vance-tenant-rehearsal-") as folder:
        path = Path(folder) / "pilot.sqlite3"
        store = Store(path, clock=lambda: NOW)
        routes, sent, received, lock = {}, [], [], Lock()
        model = ScriptedReasoner()
        for index in range(owners):
            account = f"fixture-{index:03d}"
            owner, service = f"+120255501{index:02d}", f"+131255501{index:02d}"
            sid = "AC" + f"{index + 1:032x}"
            url = f"https://local-provider.example.test/sms/{account}"
            validator = RequestValidator(f"disposable-fixture-signature-{index}")
            store.register(account, owner, service, sid, "America/Chicago")
            store.set_provisioned(account, verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (account,))

            def create(account=account, sid=sid, owner=owner, service=service, **payload):
                with lock:
                    assert payload["to"] == owner and payload["from_"] == service
                    sent.append((account, payload["body"]))
                    return SimpleNamespace(
                        sid="SM" + f"{100000 + len(sent):032x}",
                        account_sid=sid,
                        from_=service,
                        to=owner,
                        direction="outbound-api",
                    )

            routes[account] = (
                TwilioTextAdapter(
                    account=sid,
                    user_number=owner,
                    service_number=service,
                    inbound_url=url,
                    delivery_url=url + "/delivery",
                    validate=validator.validate,
                    create=create,
                    fetch=lambda **_: None,
                ),
                owner,
                service,
                sid,
                url,
                validator,
            )

        def build(current):
            return Pilot(
                current,
                reasoner=model,
                sms_adapter=lambda account: routes[account][0],
                daily_model_calls=turns,
            )

        def request(account, turn, text, *, wrong_sender=None, invalid=False):
            _, owner, service, sid, url, validator = routes[account]
            # Intentionally reuse synthetic message IDs across distinct accounts
            # to exercise the journal's tenant-qualified deduplication key.
            values = {
                "AccountSid": sid,
                "From": wrong_sender or owner,
                "To": service,
                "MessageSid": "SM" + f"{turn + 1:032x}",
                "Body": text,
                "NumMedia": "0",
            }
            return (url, values, "invalid" if invalid else validator.compute_signature(url, values))

        pilot = build(store)
        try:
            with patch(
                "requests.Session.send", side_effect=AssertionError("unexpected actual provider HTTP")
            ) as outbound:

                def ingest_owner(index):
                    account = f"fixture-{index:03d}"
                    other = f"fixture-{(index + 1) % owners:03d}"
                    local = []
                    for turn in range(turns):
                        text = prompt(index, turn)
                        original = request(account, turn, text)
                        start = perf_counter()
                        assert pilot.ingest(account, original) == "accepted"
                        local.append((perf_counter() - start) * 1000)
                        assert pilot.ingest(account, original) == "duplicate"
                        assert pilot.ingest(account, request(account, turn, text + " altered")) == "refused"
                        assert pilot.ingest(other, original) == "refused"
                        assert (
                            pilot.ingest(account, request(account, turn, text, wrong_sender=routes[other][1]))
                            == "refused"
                        )
                        assert pilot.ingest(account, request(account, turn, text, invalid=True)) == "refused"
                    return local

                start = perf_counter()
                with ThreadPoolExecutor(max_workers=workers) as executor:
                    for result in executor.map(ingest_owner, range(owners)):
                        received.extend(result)
                intake_seconds = perf_counter() - start
                assert not model.calls and not sent
                expected = owners * turns
                with store.read_db() as db:
                    assert (
                        db.execute("SELECT COUNT(*) FROM messages WHERE role='user'").fetchone()[0]
                        == expected
                    )
                    assert (
                        db.execute(
                            "SELECT COUNT(*) FROM tasks WHERE kind='conversation' AND state='waiting'"
                        ).fetchone()[0]
                        == expected
                    )
                # Re-open the same journal with a fresh pilot before processing.
                pilot.close()
                store = Store(path, clock=lambda: NOW)
                pilot = build(store)
                start = perf_counter()
                step_ms = []
                while True:
                    step = perf_counter()
                    if not pilot.run_once():
                        break
                    step_ms.append((perf_counter() - step) * 1000)
                    assert len(step_ms) <= expected * 3, "unexpected queue expansion or duplicate execution"
                drain_seconds = perf_counter() - start
                assert len(model.calls) == expected == len(sent)
                assert set(model.calls) == {(i, t) for i in range(owners) for t in range(turns)}
                assert set(sent) == {
                    (f"fixture-{i:03d}", reply(prompt(i, t))) for i in range(owners) for t in range(turns)
                }
                with store.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == 0
                    assert (
                        db.execute(
                            "SELECT COUNT(*) FROM tasks WHERE state IN ('waiting','running','proposed')"
                        ).fetchone()[0]
                        == 0
                    )
                    assert (
                        db.execute(
                            "SELECT COUNT(*) FROM tasks WHERE kind='sms' AND state='submitted'"
                        ).fetchone()[0]
                        == expected
                    )
                    assert (
                        db.execute(
                            "SELECT COUNT(*) FROM tasks WHERE kind='sms' AND state='delivered'"
                        ).fetchone()[0]
                        == 0
                    )
                for i in range(owners):
                    account = f"fixture-{i:03d}"
                    content = json.dumps(store.history(account))
                    assert set(re.findall(r"TENANT([0-9]{3})", content)) == {f"{i:03d}"}
                    assert [t for a, t in model.calls if a == i] == list(range(turns))
                assert not pilot.run_once()
                outbound.assert_not_called()
                return {
                    "evidence": "actual local SQLite + validated synthetic Twilio signatures + production worker; scripted model/submissions; not deployed carrier or scale",
                    "owners": owners,
                    "turns_per_owner": turns,
                    "intake_threads": workers,
                    "accepted": expected,
                    "deduplicated": expected,
                    "conflicting_payload_refusals": expected,
                    "wrong_route_refusals": expected,
                    "wrong_sender_refusals": expected,
                    "invalid_signature_refusals": expected,
                    "model_turns": len(model.calls),
                    "synthetic_submitted": len(sent),
                    "delivered": 0,
                    "observed_actions": 0,
                    "actual_provider_requests": 0,
                    "spend": 0,
                    "journal_reopened_before_drain": True,
                    "tenant_history_and_routing_verified": True,
                    "ordered_turns_verified": True,
                    "queue_drained": True,
                    "intake_ms": timings(received),
                    "worker_step_ms": timings(step_ms),
                    "intake_wall_seconds": round(intake_seconds, 3),
                    "drain_wall_seconds": round(drain_seconds, 3),
                }
        finally:
            pilot.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owners", type=int, default=20)
    parser.add_argument("--turns", type=int, default=3)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    result = rehearse(args.owners, args.turns, args.workers)
    (args.output / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))

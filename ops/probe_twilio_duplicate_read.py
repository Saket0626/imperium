"""Matched disposable SQLite duplicate-ingress read-lane experiment.

No runtime change. Candidate can only resolve an already committed receipt on
the classic authenticated Twilio lane; all new events, other channels and
ambiguity go through the exact existing durable transaction.
"""

import argparse
import hashlib
import hmac
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch

from imperium.pilot.store import Store
import probe_tenant_queue as probe


class CandidateStore(Store):
    def receive(self, account_id, event_id, text, **kwargs):
        if not kwargs and isinstance(text, str) and text.strip() and len(text) <= 1600 and "\x00" not in text:
            digest = hashlib.sha256(text.encode()).hexdigest()
            try:
                # Immutable committed duplicate result, read from one exact
                # account-qualified snapshot. No new event is admitted here.
                with self.read_db(timeout=0.05) as db:
                    old = db.execute(
                        "SELECT r.digest FROM receipts r JOIN accounts a ON a.id=r.account_id "
                        "WHERE r.account_id=? AND r.event_id=? AND a.sms_provider='twilio'",
                        (account_id, event_id),
                    ).fetchone()
                if old is not None:
                    return "duplicate" if hmac.compare_digest(old[0], digest) else "refused"
            except sqlite3.OperationalError:
                # A read snapshot is an optimization, not an admission gate.
                # The prior transaction and its existing fences decide.
                pass
        return super().receive(account_id, event_id, text, **kwargs)


def matched(owners, turns, workers):
    baseline = probe.rehearse(owners, turns, workers)
    with patch.object(probe, "Store", CandidateStore):
        candidate = probe.rehearse(owners, turns, workers)
    exact_fields = (
        "accepted",
        "deduplicated",
        "conflicting_payload_refusals",
        "wrong_route_refusals",
        "wrong_sender_refusals",
        "invalid_signature_refusals",
        "model_turns",
        "synthetic_submitted",
        "delivered",
        "observed_actions",
        "actual_provider_requests",
        "spend",
        "journal_reopened_before_drain",
        "tenant_history_and_routing_verified",
        "ordered_turns_verified",
        "queue_drained",
    )
    integrity = all(baseline[key] == candidate[key] for key in exact_fields)
    if not integrity:
        raise AssertionError("candidate changed exact receipt/routing/history/effect grading")

    def ratio(key):
        return candidate["intake_ms"][key] / baseline["intake_ms"][key]

    gate = (
        ratio("p95_ms") <= 0.90
        and ratio("median_ms") <= 1.10
        and ratio("max_ms") <= 1.10
        and candidate["intake_wall_seconds"] <= 1.10 * baseline["intake_wall_seconds"]
    )
    return {
        "baseline": baseline,
        "candidate": candidate,
        "integrity": integrity,
        "timing_gate": gate,
        "median_ratio": ratio("median_ms"),
        "p95_ratio": ratio("p95_ms"),
        "max_ratio": ratio("max_ms"),
        "production_changed": False,
        "evidence": "matched disposable exact signed event and durable serial worker; scripted model/provider submissions, no live carrier",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owners", type=int, default=40)
    parser.add_argument("--turns", type=int, default=7)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = matched(args.owners, args.turns, args.workers)
    (args.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

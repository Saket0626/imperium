"""Exercise an owned Messages worker with pinned local inference and synthetic transport."""

import argparse
from contextlib import closing
from pathlib import Path
import socket
import sqlite3
from tempfile import TemporaryDirectory
import time

from imperium.messages_conversation import (
    MessagesConversation, MessagesDelivery, MessagesEvent, MessagesRoute,
    MessagesIngressProof, MessagesOutboundRoute, messages_ingress_verifier, messages_outbound_submitter,
)
from imperium.native_web import CanvasAuthControlClient, PairedApplication


def start_runtime(runtime):
    runtime.start()
    deadline = time.monotonic() + 45
    status = runtime.status()
    while status["state"] == "loading" and time.monotonic() < deadline:
        time.sleep(0.1)
        status = runtime.status()
    if status["state"] != "ready":
        raise RuntimeError(f'Local runtime did not become ready ({status["state"]}, {status["reason"]})')


def probe(assets, manifest, root):
    state = root / "state"
    route = MessagesRoute("synthetic-assistant", "synthetic-thread", "synthetic-participant")
    current_grant = "synthetic-grant"
    events = {
        "first-proof": MessagesEvent(route, "first", "Remember the code word is MAPLE. Reply with MAPLE only.", grant=current_grant),
        "follow-proof": MessagesEvent(route, "follow", "What was my code word? Reply with the word only.", grant=current_grant),
        "superseded-proof": MessagesEvent(route, "superseded", "Reply with synthetic marker LANTERN.", grant=current_grant),
        "newer-proof": MessagesEvent(route, "newer", "Reply with MAPLE only.", grant=current_grant),
        "stopped-proof": MessagesEvent(route, "stopped", "Reply with MAPLE only.", grant=current_grant),
        "queued-proof": MessagesEvent(route, "queued", "Reply with MAPLE only.", grant=current_grant),
    }
    submissions = []
    receipts = {}

    transport = "iMessage"
    allows_fallback = False

    def prepare(destination, grant):
        assert destination == route and grant == current_grant
        return MessagesOutboundRoute(destination, transport, True, allows_fallback, send)

    def send(identifier, reply):
        assert identifier not in receipts
        submissions.append(reply)
        other_route = MessagesRoute(route.assistant, "other-thread", route.participant)
        for proof in (
            MessagesDelivery(route, identifier, "delivered", transport="SMS"),
            MessagesDelivery(other_route, identifier, "delivered", transport="iMessage"),
            MessagesDelivery(route, "unknown-dispatch", "delivered", transport="iMessage"),
        ):
            receipts[identifier] = proof
            assert worker.reconcile_delivery(identifier) == "refused"
            assert worker.route_status()["latest_reply"]["delivery"] == "unconfirmed"
        receipts[identifier] = MessagesDelivery(route, identifier, "delivered", transport="iMessage")
        assert worker.reconcile_delivery(identifier) == "delivered"
        return True

    worker = None

    refused_reads = []

    def resolve(ingress):
        if ingress == "grant-changes-during-read":
            def stale_body():
                nonlocal current_grant
                current_grant = "synthetic-replacement-during-read"
                return "STOP"

            return MessagesIngressProof(route, "stale-body", "incoming", "iMessage",
                                        True, current_grant, stale_body)
        if ingress in ("carrier-proof", "unknown-transport", "group-proof", "outgoing-proof"):

            # Give every negative fixture the same route and current grant.
            transport = {"carrier-proof": "SMS", "unknown-transport": None}.get(ingress, "iMessage")
            direction = "outgoing" if ingress == "outgoing-proof" else "incoming"

            def read_refused_text():
                refused_reads.append(ingress)
                return "STOP"

            return MessagesIngressProof(route, ingress, direction, transport, ingress != "group-proof",
                                        current_grant, read_refused_text)
        event = events.get(ingress)
        if event is None:
            return None
        return MessagesIngressProof(event.route, event.identifier, "incoming", "iMessage",
                                    True, event.grant, lambda: event.text)

    def factory(workspace, runtime):
        nonlocal worker
        worker = MessagesConversation(
            workspace / "messages.sqlite", route, runtime,
            verify=messages_ingress_verifier(route, resolve, authorized=lambda _: current_grant), authorized=lambda _: current_grant, submit=messages_outbound_submitter(route, prepare),
            verify_delivery=receipts.get,
        )
        return worker

    epoch = "a" * 32
    owner, child = socket.socketpair()
    with owner, child:
        app = PairedApplication(
            str(state), 0, "b" * 32, str(root / "native"), auth_socket=child, auth_epoch=epoch,
            messages_factory=factory, messages_route=route,
            inference_assets=assets, inference_manifest=manifest,
        )
        runtime = app.server.runtime
        try:
            assert worker.uses_runtime(runtime)
            assert runtime.status()["state"] == "stopped"
            start_runtime(runtime)
            control = CanvasAuthControlClient(owner, epoch, None, gmail_only=True)
            try:
                original_grant = current_grant
                stale = worker.receive_from_transport("grant-changes-during-read")
                assert stale.disposition == "refused" and not stale.retry_later
                assert current_grant != original_grant and not submissions
                assert worker.route_status() == {"phase": "enabled"}
                current_grant = original_grant
                with closing(sqlite3.connect(state / "messages.sqlite")) as db:
                    assert db.execute("SELECT COUNT(*) FROM messages_receipts").fetchone() == (0,)
                assert worker.receive(events["first-proof"]) == "refused"
                assert worker.receive("first-proof") == "accepted"
                assert worker.receive("follow-proof") == "accepted"
                assert worker.receive("follow-proof") == "duplicate-accepted"
                assert len(submissions) == 2
                assert all(reply.strip().upper() == "MAPLE" for reply in submissions)
                status = control.request("messages-route-status")
                assert status["latest_reply"] == {"submission": "accepted", "delivery": "delivered"}
                runtime.stop()
                deferred = worker.receive_from_transport("stopped-proof")
                assert deferred.disposition == "model-retry" and deferred.retry_later
                assert len(submissions) == 2
                for ingress in ("carrier-proof", "unknown-transport", "group-proof", "outgoing-proof"):
                    refused = worker.receive_from_transport(ingress)
                    assert refused.disposition == "refused" and not refused.retry_later
                assert refused_reads == [] and len(submissions) == 2
                with closing(sqlite3.connect(state / "messages.sqlite")) as db:
                    assert db.execute(
                        "SELECT event, disposition FROM messages_receipts ORDER BY rowid DESC LIMIT 1"
                    ).fetchone() == ("stopped", "model-retry")
                start_runtime(runtime)
                recovered = worker.receive_from_transport("stopped-proof")
                assert recovered.disposition == "accepted" and not recovered.retry_later
                assert worker.receive("stopped-proof") == "duplicate-accepted"
                assert len(submissions) == 3
                runtime.stop()
                deferred = worker.receive_from_transport("superseded-proof")
                assert deferred.disposition == "model-retry" and deferred.retry_later
                start_runtime(runtime)
                newer = worker.receive_from_transport("newer-proof")
                assert newer.disposition == "accepted" and not newer.retry_later
                superseded = worker.receive_from_transport("superseded-proof")
                assert superseded.disposition == "duplicate-superseded" and not superseded.retry_later
                assert len(submissions) == 4
                assert b"LANTERN" not in (state / "messages.sqlite").read_bytes()
                with closing(sqlite3.connect(state / "messages.sqlite")) as db, db:
                    db.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON messages_receipts "
                               "BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END")
                deferred = worker.receive_from_transport("queued-proof")
                assert deferred.disposition == "receipt-unavailable" and deferred.retry_later
                with closing(sqlite3.connect(state / "messages.sqlite")) as db, db:
                    db.execute("DROP TRIGGER fail_receipt")
                assert control.request("messages-route-pause", human_confirmed=True)["phase"] == "opted-out"
                assert worker.receive("first-proof") == "refused"
                current_grant = "synthetic-fresh-grant"
                ticket = control.request("messages-route-status")["resume_ticket"]
                resumed = control.request("messages-route-resume", resume_ticket=ticket, human_confirmed=True)
                assert resumed["phase"] == "enabled"
                stale = worker.receive_from_transport("queued-proof")
                assert stale.disposition == "refused" and not stale.retry_later
                assert len(submissions) == 4
                events["fresh-proof"] = MessagesEvent(route, "fresh", "Reply with MAPLE only.", grant=current_grant)
                assert worker.receive_from_transport("fresh-proof").disposition == "accepted"
                assert len(submissions) == 5
                events["identity-proof"] = MessagesEvent(
                    route, "identity", "What is your name? Reply with your name only.", grant=current_grant)
                assert worker.receive("identity-proof") == "accepted"
                assert submissions[-1].strip().rstrip(".").casefold() == "vance"
                last_delivery = next(reversed(receipts.values()))
                transport = "SMS"
                events["carrier-outbound"] = MessagesEvent(
                    route, "carrier-outbound", "Show my Google Calendar tomorrow", grant=current_grant)
                refused = worker.receive_from_transport("carrier-outbound")
                assert refused.disposition == "refused" and not refused.retry_later
                assert len(submissions) == 6
                transport = "iMessage"
                allows_fallback = True
                events["fallback-outbound"] = MessagesEvent(
                    route, "fallback-outbound", "Show my Google Calendar tomorrow", grant=current_grant)
                refused = worker.receive_from_transport("fallback-outbound")
                assert refused.disposition == "refused" and not refused.retry_later
                assert len(submissions) == 6
                allows_fallback = False
                events["restart-proof"] = MessagesEvent(
                    route, "restart", "Reply with MAPLE only.", grant=current_grant)
                runtime.stop()
                queued = worker.receive_from_transport("restart-proof")
                assert queued.disposition == "model-retry" and queued.retry_later
            finally:
                control.close()
        finally:
            app.close()
        assert runtime.status()["state"] == "stopped"

    assert worker.receive_from_transport("restart-proof").disposition == "refused"

    owner, child = socket.socketpair()
    with owner, child:
        replacement = PairedApplication(
            str(state), 0, "b" * 32, str(root / "native"), auth_socket=child, auth_epoch=epoch,
            messages_factory=factory, messages_route=route,
            inference_assets=assets, inference_manifest=manifest,
        )
        try:
            assert replacement.server.runtime is not runtime
            assert worker.route_status()["latest_reply"] == {
                "submission": "accepted", "delivery": "delivered",
            }
            dispatch = last_delivery.dispatch_id
            receipts[dispatch] = last_delivery
            assert worker.reconcile_delivery(dispatch) == "duplicate-delivered"
            receipts[dispatch] = MessagesDelivery(route, dispatch, "undelivered", transport="iMessage")
            assert worker.reconcile_delivery(dispatch) == "delivery-conflict"
            receipts[dispatch] = last_delivery
            assert worker.route_status()["latest_reply"]["delivery"] == "delivered"
            assert len(submissions) == 6
            start_runtime(replacement.server.runtime)
            recovered = worker.receive_from_transport("restart-proof")
            assert recovered.disposition == "accepted" and not recovered.retry_later
            assert worker.receive_from_transport("restart-proof").disposition == "duplicate-accepted"
            assert len(submissions) == 7 and submissions[-1].strip().upper() == "MAPLE"
        finally:
            replacement.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="imperium-messages-model-") as directory:
        probe(args.assets, args.manifest, Path(directory).resolve())
    print("Local model, synthetic Messages follow-up, retry, supersession, diagnostics and pause passed.")


if __name__ == "__main__":
    main()

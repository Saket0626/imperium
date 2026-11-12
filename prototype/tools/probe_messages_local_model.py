"""Exercise an owned Messages worker with pinned local inference and synthetic transport."""

import argparse
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import time

from imperium.messages_conversation import (
    MessagesConversation, MessagesDelivery, MessagesEvent, MessagesRoute,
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
    events = {
        "first-proof": MessagesEvent(route, "first", "Remember the code word is MAPLE. Reply with MAPLE only."),
        "follow-proof": MessagesEvent(route, "follow", "What was my code word? Reply with the word only."),
        "stopped-proof": MessagesEvent(route, "stopped", "Reply with MAPLE only."),
    }
    submissions = []
    receipts = {}

    def submit(destination, grant, identifier, reply, authorize):
        if not authorize():
            return False
        assert destination == route and grant == "synthetic-grant"
        assert identifier not in receipts
        submissions.append(reply)
        receipts[identifier] = MessagesDelivery(destination, identifier, "delivered")
        assert worker.reconcile_delivery(identifier) == "delivered"
        return True

    worker = None

    def factory(workspace, runtime):
        nonlocal worker
        worker = MessagesConversation(
            workspace / "messages.sqlite", route, runtime,
            verify=events.get, authorized=lambda _: "synthetic-grant", submit=submit,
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
                assert worker.receive(events["first-proof"]) == "refused"
                assert worker.receive("first-proof") == "accepted"
                assert worker.receive("follow-proof") == "accepted"
                assert worker.receive("follow-proof") == "duplicate-accepted"
                assert len(submissions) == 2
                assert all(reply.strip().upper() == "MAPLE" for reply in submissions)
                status = control.request("messages-route-status")
                assert status["latest_reply"] == {"submission": "accepted", "delivery": "delivered"}
                runtime.stop()
                assert worker.receive("stopped-proof") == "model-retry"
                assert len(submissions) == 2
                start_runtime(runtime)
                assert worker.receive("stopped-proof") == "accepted"
                assert worker.receive("stopped-proof") == "duplicate-accepted"
                assert len(submissions) == 3
                assert control.request("messages-route-pause", human_confirmed=True)["phase"] == "opted-out"
                assert worker.receive("first-proof") == "refused"
            finally:
                control.close()
        finally:
            app.close()
        assert runtime.status()["state"] == "stopped"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="imperium-messages-model-") as directory:
        probe(args.assets, args.manifest, Path(directory).resolve())
    print("Local model, synthetic Messages follow-up, replay, diagnostics and pause passed.")


if __name__ == "__main__":
    main()

"""Actual child-process loss with an intercepted, file-backed synthetic mailbox.

Uses the existing GoogleHTTP fixture, real GoogleConnector/journals and shared
assistant. No network provider, SMS adapter or language model is attached.
"""

import argparse
from copy import deepcopy
from email import policy
from email.parser import BytesParser
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from cryptography.fernet import Fernet

from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, EncryptedTokenStore, GoogleConnector, SCOPES
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store


ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "prototype/tests"
NOW = 1794938820.0
PAYLOAD = {"to": "work@example.test", "subject": "Private plan", "body": "Draft seven."}
CHILD = r"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[2])
from test_pilot_google import GoogleHTTP
from imperium.pilot.store import Store
from imperium.pilot.engine import Pilot
from imperium.pilot.google import GoogleConnector, EncryptedTokenStore, CAPABILITIES
directory, action_id = Path(sys.argv[1]), sys.argv[3]
class DurableMailbox(GoogleHTTP):
    def request(self, method, url, **kwargs):
        value = super().request(method, url, **kwargs)
        with (directory / 'mailbox.json').open('w', encoding='utf-8') as out:
            json.dump({'messages': self.messages, 'send_count': self.send_count}, out)
            out.flush()
            os.fsync(out.fileno())
        if method == 'GET' and url.endswith('/messages/sent1'):
            os._exit(23)  # After accepted API ID journal; no Python finally/cleanup.
        return value
http = DurableMailbox()
http.rewrite_message_id = True
store = Store(directory / 'pilot.sqlite3', clock=lambda:1794938820.)
tokens = EncryptedTokenStore(directory / 'tokens', os.environ['VANCE_FIXTURE_KEY'].encode())
with store.db() as db:
    db.execute("UPDATE tasks SET state='running',lease='crash',lease_until=?,attempts=1 WHERE id=?", (1794938940., action_id))
pilot = Pilot(store, reasoner=None, sms_adapter=None, capabilities=CAPABILITIES,
    connector=lambda _:GoogleConnector('fixture',tokens,session=http,clock=lambda:1794938820.))
pilot._action(store.task(action_id))
raise SystemExit(24)  # Wrong boundary: the crash hook must actually fire.
"""


class Proposal:
    def __init__(self):
        self.calls = 0

    def respond(self, **context):
        self.calls += 1
        return {"reply": "Proposed.", "action": {"name": "gmail.send", "arguments": deepcopy(PAYLOAD)}}, {}


def _turn(session, text):
    return session.generate(text, *session.begin(text))


def run_case(directory, profile, correction):
    sys.path.insert(0, str(TESTS))
    try:
        from test_pilot_google import GoogleHTTP
    finally:
        sys.path.pop(0)
    clock = [NOW]
    store = Store(directory / "pilot.sqlite3", clock=lambda: clock[0])
    store.register("fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
    store.set_provisioned("fixture", verified=True)
    store.set_preferences("fixture", {"communication": {"wording_profile": profile}})
    with store.db() as db:
        db.execute("UPDATE accounts SET enabled=1")
    key = Fernet.generate_key()
    tokens = EncryptedTokenStore(directory / "tokens", key)
    tokens.save(
        "fixture",
        {
            "access_token": "fixture-access",
            "refresh_token": "fixture-refresh",
            "client_id": "fixture-client",
            "client_secret": "fixture-secret",
            "expires_at": NOW + 3600,
            "scopes": list(SCOPES),
            "email": "owner@example.test",
            "subject": "fixture-owner",
        },
    )
    model = Proposal()
    pilot = Pilot(store, reasoner=model, sms_adapter=None, capabilities=CAPABILITIES, daily_model_calls=20)
    session = LocalVoiceSession(pilot, "fixture")
    try:
        action_id = _turn(session, "Draft this exact email for review.")["action_id"]
        if not store.approve("fixture", action_id):
            raise AssertionError("fixture-approval-failed")
    finally:
        session.close()
    environment = {
        name: value
        for name, value in os.environ.items()
        if name.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "COMSPEC"}
    }
    environment["VANCE_FIXTURE_KEY"] = key.decode()
    process = subprocess.run(
        [sys.executable, "-c", CHILD, str(directory), str(TESTS), action_id],
        env=environment,
        capture_output=True,
        timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if process.returncode != 23:
        raise AssertionError("child-did-not-exit-at-accepted-boundary:" + str(process.returncode))
    mailbox = json.loads((directory / "mailbox.json").read_text(encoding="utf-8"))
    http = GoogleHTTP()
    http.messages, http.send_count = mailbox["messages"], mailbox["send_count"]
    store = Store(directory / "pilot.sqlite3", clock=lambda: clock[0])
    reopened = EncryptedTokenStore(directory / "tokens", key)
    pilot = Pilot(
        store,
        reasoner=model,
        sms_adapter=None,
        capabilities=CAPABILITIES,
        daily_model_calls=20,
        connector=lambda _: GoogleConnector("fixture", reopened, session=http, clock=lambda: clock[0]),
    )
    session = LocalVoiceSession(pilot, "fixture")
    try:
        before = _turn(session, "status " + action_id)
        # Different channel changes presentation context; the approved effect survives.
        store.receive("fixture", "crew-on", "Company on crew")
        store.receive("fixture", "crew-off", "Company off")
        stale_ack = session.acknowledge(before["generation"], len(before["text"]), complete=True)
        clock[0] += 121
        repair = _turn(session, correction)
        with store.db() as db:
            job = db.execute("SELECT id FROM tasks WHERE kind='revision_reconcile'").fetchone()
        if job is None:
            raise AssertionError("read-only-reconciliation-not-queued")
        for _ in range(12):
            if store.task(job[0])["state"] == "verified":
                break
            with store.db() as db:
                # No SMS adapter is attached. Retire only synthetic unissued
                # notifications so the real worker can exercise its read job.
                db.execute("UPDATE tasks SET state='cancelled' WHERE kind='sms' AND state='waiting'")
            pilot.run_once()
        after = _turn(session, "status " + action_id)
        original = store.task(action_id)
        message = BytesParser(policy=policy.default).parsebytes(
            base64.urlsafe_b64decode(http.messages["sent1"]["raw"])
        )
        checks = {
            "child_exit_after_acceptance": process.returncode == 23,
            "unknown_before_reconciliation": before["timing"]["work_status"]["state"] == "running"
            and before["timing"]["work_status"]["stage"] == "issuing",
            "old_normal_ack_rejected": stale_ack is False,
            "read_job_verified": store.task(job[0])["state"] == "verified",
            "same_original_verified": original["state"] == "verified" and original["id"] == action_id,
            "one_send": http.send_count == 1,
            "exact_recipient_subject_body": str(message["To"]) == PAYLOAD["to"]
            and str(message["Subject"]) == PAYLOAD["subject"]
            and message.get_content().strip() == PAYLOAD["body"],
            "recovery_only_gets": bool(http.calls) and all(call[0] == "GET" for call in http.calls),
            "one_fixture_model_call": model.calls == 1,
            "no_replacement_action": repair["action_id"] is None,
            "saved_receipt_status": after["timing"]["work_status"]["state"] == "verified"
            and "Recipient delivery is unconfirmed." in after["text"],
        }
        # An authenticated-transport-equivalent core callback may beat local
        # acceptance persistence. No provider/handset callback is claimed here.
        with store.db() as db:
            notice_id = db.execute(
                "SELECT id FROM tasks WHERE kind='sms' AND parent=? ORDER BY rowid DESC LIMIT 1", (job[0],)
            ).fetchone()[0]
            db.execute(
                "UPDATE tasks SET state='running',lease='callback',lease_until=? WHERE id=?",
                (clock[0] + 120, notice_id),
            )
        notice = store.task(notice_id)
        allowed = store.prepare_sms(notice)["allowed"]
        receipt_id = "SM" + "9" * 32
        delivered = store.delivery("fixture", notice_id, receipt_id, "delivered")
        late_acceptance = store.finish(notice, "submitted", result={"external_id": receipt_id})
        callbacks = [
            delivered,
            store.delivery("fixture", notice_id, receipt_id, "delivered"),
            store.delivery("fixture", notice_id, receipt_id, "undelivered"),
            store.delivery("fixture", notice_id, "SM" + "8" * 32, "delivered"),
        ]
        checks["callback_ordering"] = (
            allowed
            and callbacks == ["reconciled", "duplicate", "refused", "refused"]
            and late_acceptance is False
        )
        checks["sms_delivery_is_not_mail_delivery"] = (
            store.task(action_id)["result"]["data"]["recipient_delivery"] == "unknown"
        )
        with store.db() as db:
            tasks = [dict(row) for row in db.execute("SELECT * FROM tasks ORDER BY rowid")]
        checks["only_one_action"] = sum(row["kind"] == "action" for row in tasks) == 1
        return {
            "profile": profile,
            "correction": correction,
            "checks": checks,
            "pass": all(checks.values()),
            "before": before,
            "after": after,
            "callbacks": callbacks,
            "tasks": tasks,
            "mailbox": {
                "to": str(message["To"]),
                "subject": str(message["Subject"]),
                "body": message.get_content(),
                "send_count": http.send_count,
            },
            "recovery_requests": [{"method": row[0], "url": row[1]} for row in http.calls],
        }
    finally:
        session.close()


def run_matrix(*, runs=2, profiles=("friend", "butler", "robotic")):
    phrases = (
        "Actually, change the recipient to robin@example.test.",
        "Correction: the recipient is robin@example.test.",
        "Make that robin@example.test for the recipient.",
    )
    records = []
    with TemporaryDirectory(prefix="vance-recovery-matrix-") as temporary:
        for repeat in range(runs):
            for index, profile in enumerate(profiles):
                directory = Path(temporary) / f"{repeat}-{profile}"
                directory.mkdir()
                record = run_case(directory, profile, phrases[index % len(phrases)])
                record["repeat"] = repeat + 1
                records.append(record)
    return {
        "version": 1,
        "records": records,
        "passed": sum(row["pass"] for row in records),
        "total": len(records),
        "evidence": "actual abrupt child exit; intercepted/file-backed synthetic mailbox; real local journals/worker",
        "actual_model_calls": 0,
        "actual_provider_writes": 0,
        "actual_sms_or_phone_session": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runs", type=int, choices=(1, 2, 3), default=2)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("use a new report path to preserve evidence")
    result = run_matrix(runs=args.runs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "records"}))
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

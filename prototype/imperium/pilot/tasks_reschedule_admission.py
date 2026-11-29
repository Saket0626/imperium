"""Separate central authority and historical source fence for exact task date correction.

The encrypted credential store is not authority by itself; only the owner
journal can admit a revision or retire its pending operations. No read grant
or model-generated operation is allowed to mutate this fence.
"""

from .google_tasks_reschedule_provider import RESCHEDULE, NAMESPACE


def migrate(db):
    # Called inside Store's serialized initialization transaction. Route
    # changes advance this namespace independently of other read grants.
    db.execute("""CREATE TABLE IF NOT EXISTS tasks_reschedule_admission (
        account_id TEXT PRIMARY KEY REFERENCES accounts(id),
        epoch INTEGER NOT NULL CHECK(epoch>=0),
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        published_epoch INTEGER,
        event TEXT CHECK(event IN ('connected','revoked')),
        CHECK((revision=0 AND event IS NULL) OR (revision>0 AND event IS NOT NULL))
    )""")
    db.execute(
        "INSERT OR IGNORE INTO tasks_reschedule_admission(account_id,epoch) SELECT id,epoch+1 FROM accounts"
    )
    db.execute("""CREATE TRIGGER IF NOT EXISTS tasks_reschedule_owner_insert AFTER INSERT ON accounts BEGIN
        INSERT INTO tasks_reschedule_admission(account_id,epoch) VALUES(NEW.id,NEW.epoch+1); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS tasks_reschedule_owner_change
        AFTER UPDATE OF owner,number,provider_account,sms_provider,enabled,provisioned ON accounts
        WHEN OLD.owner IS NOT NEW.owner OR OLD.number IS NOT NEW.number
            OR OLD.provider_account IS NOT NEW.provider_account OR OLD.sms_provider IS NOT NEW.sms_provider
            OR OLD.enabled IS NOT NEW.enabled OR OLD.provisioned IS NOT NEW.provisioned
        BEGIN
            UPDATE tasks_reschedule_admission SET epoch=epoch+1 WHERE account_id=NEW.id;
            UPDATE tasks SET state=CASE WHEN stage='issuing' THEN 'uncertain' ELSE 'cancelled' END,
                error='tasks-reschedule-route-changed',lease=NULL,lease_until=NULL
                WHERE account_id=NEW.id AND kind='action' AND json_extract(args,'$.name')='tasks.task.reschedule'
                AND state IN ('proposed','waiting','running');
        END""")


def _row(db, account_id):
    return db.execute(
        "SELECT a.epoch AS owner_epoch,w.epoch AS admission_epoch,w.revision,w.event,w.published_epoch "
        "FROM tasks_reschedule_admission w JOIN accounts a ON a.id=w.account_id "
        "WHERE w.account_id=? AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local'",
        (account_id,),
    ).fetchone()


def current_fence(store, account_id):
    from .google_tasks_reschedule_setup import RescheduleAdmissionFence

    with store.read_db() as db:
        row = _row(db, account_id)
        return (
            RescheduleAdmissionFence(
                **{k: row[k] for k in ("owner_epoch", "admission_epoch", "revision", "event")}
            )
            if row is not None
            else None
        )


def admission_epoch(store, account_id):
    with store.read_db() as db:
        row = _row(db, account_id)
        return row["admission_epoch"] if row is not None else None


def current(db, account_id, binding):
    if (
        type(binding) is not dict
        or set(binding) != {"revision", "admission_epoch"}
        or type(binding["revision"]) is not int
        or type(binding["admission_epoch"]) is not int
        or binding["revision"] <= 0
        or binding["admission_epoch"] < 0
    ):
        return False
    row = _row(db, account_id)
    return bool(
        row
        and row["event"] == "connected"
        and row["published_epoch"] == row["admission_epoch"]
        and all(row[key] == value for key, value in binding.items())
    )


def apply_change(store, namespace, account_id, expected_epoch, revision, event, *, expected_owner_epoch=None):
    """Only a setup/revoke-bound owner epoch can publish a new revision.

    An unbound recovery callback may recognize exact committed publication,
    but cannot finish an unapproved/abandoned staged credential mutation.
    """
    if (
        namespace != NAMESPACE
        or type(expected_epoch) is not int
        or type(revision) is not int
        or not 0 <= expected_epoch < 2**63 - 2
        or not 0 < revision < 2**63 - 1
        or type(event) is not str
        or event not in {"connected", "revoked"}
    ):
        return None
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        old = _row(db, account_id)
        if old is None:
            return None
        if revision == old["revision"]:
            return (
                expected_epoch + 1
                if (
                    old["event"] == event
                    and old["admission_epoch"] == old["published_epoch"] == expected_epoch + 1
                )
                else None
            )
        if (
            type(expected_owner_epoch) is not int
            or old["owner_epoch"] != expected_owner_epoch
            or old["admission_epoch"] != expected_epoch
            or revision <= old["revision"]
            or (event == "connected" and revision != old["revision"] + 1)
        ):
            return None
        db.execute(
            "UPDATE tasks_reschedule_admission SET epoch=?,published_epoch=?,revision=?,event=? WHERE account_id=?",
            (expected_epoch + 1, expected_epoch + 1, revision, event, account_id),
        )
        store._advance_read_context(db, account_id)
        # Explicitly retire only this write namespace. Never retry or describe
        # an operation already crossing the dispatch boundary as cancelled.
        db.execute(
            "UPDATE tasks SET state=CASE WHEN stage='issuing' THEN 'uncertain' ELSE 'cancelled' END, "
            "error='tasks-reschedule-connection-changed',lease=NULL,lease_until=NULL "
            "WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? "
            "AND state IN ('proposed','waiting','running')",
            (account_id, RESCHEDULE),
        )
        return expected_epoch + 1


def source_current(db, account_id, approval, state):
    """Check historical exact owner-confirmed creation against protected source.

    Call only with actual encrypted create journal recovery and its exact
    status (source_reference independently rechecks both). Historical source
    epoch must equal the original session/approval, not today's global epoch,
    which advances when connecting the independent reschedule grant. Current
    create admission is required; it is evidence provenance, not authority for
    reschedule. Live scope/session and independent grant are caller gates.
    """
    from datetime import datetime, timezone
    import math
    import json
    import sqlite3

    from . import tasks_create_admission
    from .contracts import ProviderError
    from .google import _unique_json_object, _reject_json_constant
    from .google_tasks_create_provider import CREATE, TaskCreateApproval, canonical_arguments
    from .google_tasks_provider import _timestamp, _matches, _HASH, tasklist_id
    from .presence import private_action
    from .privacy import blocked
    from .store import _action_digest, encode
    from .studio_tasks_create import arguments, central_receipt_matches

    def seconds(value):
        return datetime.fromisoformat(_timestamp(value).replace("Z", "+00:00")).timestamp()

    try:
        if (
            type(approval) is not TaskCreateApproval
            or approval.account_id != account_id
            or type(state) is not dict
            or set(state) != {"state", "task_id", "verified_at", "last_verified_at", "receipt_digest"}
            or state["state"] != "verified"
            or not _matches(state["receipt_digest"], _HASH)
            or not tasklist_id(state["task_id"])
            or not seconds(state["verified_at"]) <= seconds(state["last_verified_at"])
            or type(approval.approved_at) not in (int, float)
            or type(approval.expires_at) not in (int, float)
            or not math.isfinite(approval.approved_at)
            or not math.isfinite(approval.expires_at)
            or datetime.fromtimestamp(approval.approved_at, timezone.utc).timestamp()
            > seconds(state["verified_at"])
            or not approval.approved_at < approval.expires_at <= approval.approved_at + 120
        ):
            return False
        row = db.execute(
            "SELECT t.* FROM tasks t JOIN accounts a ON a.id=t.account_id "
            "WHERE t.account_id=? AND t.id=? AND t.kind='action' AND t.state='verified' "
            "AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local'",
            (account_id, approval.operation_id),
        ).fetchone()
        if (
            row is None
            or row["epoch"] != approval.task_epoch
            or row["stage"] != "issuing"
            or row["approval_binding"] is not None
            or row["approved_until"] != approval.approved_at + 120
            or row["action_digest"] is None
            or row["action_digest"][:32] != approval.review_id
            or blocked(db, account_id, approval.operation_id)
            or private_action(db, account_id, approval.operation_id)
            or db.execute(
                "SELECT 1 FROM revision_holds WHERE target_id=?", (approval.operation_id,)
            ).fetchone()
            is not None
        ):
            return False

        def parse(value):
            return json.loads(
                value, object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant
            )

        envelope, receipt = parse(row["args"]), parse(row["result"])
        binding = {"revision": approval.revision, "admission_epoch": approval.admission_epoch}
        if (
            type(envelope) is not dict
            or envelope.get("name") != CREATE
            or envelope.get("approval_required") is not True
            or {
                "messages_binding",
                "lead_workflow",
                "todo_create_binding",
                "tasks_reschedule_binding",
                "external_read",
                "canvas_revision",
                "read_admission_epoch",
            }.intersection(envelope)
            or envelope.get("tasks_create_binding") != binding
            or not tasks_create_admission.current(db, account_id, binding)
            or canonical_arguments(CREATE, envelope.get("arguments")) != approval.args
            or envelope["arguments"] != approval.args
            or _action_digest(account_id, approval.operation_id, envelope) != row["action_digest"]
            or not central_receipt_matches(receipt)
            or receipt["retrieved_at"] != state["last_verified_at"]
        ):
            return False
        marker = envelope.get("local_review")
        if (
            type(marker) is not dict
            or set(marker) != {"session_id", "generation", "event_id"}
            or marker["session_id"] != approval.session_id
            or type(marker["generation"]) is not int
            or marker["generation"] < 0
            or type(marker["event_id"]) is not str
            or blocked(db, account_id, marker["event_id"])
        ):
            return False
        # Historical provenance, not a revived live session or focus.
        origin = db.execute(
            "SELECT 1 FROM local_voice_turns t JOIN local_voice_sessions s ON s.id=t.session_id "
            "AND s.account_id=t.account_id JOIN studio_session_origins o ON o.session_id=s.id "
            "JOIN owner_action_links l ON l.account_id=t.account_id AND l.event_id=t.event_id "
            "AND l.action_id=t.action_id WHERE t.account_id=? AND t.event_id=? AND t.session_id=? "
            "AND t.generation=? AND t.action_id=? AND s.epoch=? AND o.mode='normal' "
            "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=t.account_id AND c.event_id=t.event_id)",
            (
                account_id,
                marker["event_id"],
                marker["session_id"],
                marker["generation"],
                approval.operation_id,
                approval.task_epoch,
            ),
        ).fetchone()
        if origin is None:
            return False
        source = db.execute(
            "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
            (account_id, marker["event_id"]),
        ).fetchall()
        proposals = db.execute(
            "SELECT 1 FROM activity WHERE account_id=? AND task_id=? AND event='channel-proposal' AND detail=? LIMIT 2",
            (
                account_id,
                approval.operation_id,
                encode({"source": "local-browser", "event_id": marker["event_id"]}),
            ),
        ).fetchall()
        reviewed = db.execute(
            "SELECT created FROM activity WHERE account_id=? AND task_id=? AND event='local-review-approved' AND detail=? LIMIT 2",
            (account_id, approval.operation_id, encode({"digest": row["action_digest"], "source": marker})),
        ).fetchall()
        return (
            len(source) == 1
            and arguments(source[0][0]) == approval.args
            and len(proposals) == 1
            and len(reviewed) == 1
            and reviewed[0][0] == approval.approved_at
        )
    except (
        ProviderError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        sqlite3.Error,
        OverflowError,
        RecursionError,
    ):
        return False

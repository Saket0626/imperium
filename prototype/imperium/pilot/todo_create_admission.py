"""Separate central authority fence for an explicitly reviewed Microsoft To Do write.

The encrypted credential store is not authority by itself; only the owner
journal can admit a revision or retire its pending operations. No read grant
or model-generated operation is allowed to mutate this fence.
"""

from dataclasses import dataclass

from .microsoft_todo_create_provider import CREATE, NAMESPACE


@dataclass(frozen=True)
class CreateAdmissionFence:
    owner_epoch: int
    admission_epoch: int
    revision: int
    event: str | None


def migrate(db):
    # Called inside Store's serialized initialization transaction. Route
    # changes advance this namespace independently of other read grants.
    db.execute("""CREATE TABLE IF NOT EXISTS todo_create_admission (
        account_id TEXT PRIMARY KEY REFERENCES accounts(id),
        epoch INTEGER NOT NULL CHECK(epoch>=0),
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        published_epoch INTEGER,
        event TEXT CHECK(event IN ('connected','revoked')),
        CHECK((revision=0 AND event IS NULL) OR (revision>0 AND event IS NOT NULL))
    )""")
    db.execute(
        "INSERT OR IGNORE INTO todo_create_admission(account_id,epoch) SELECT id,epoch+1 FROM accounts"
    )
    db.execute("""CREATE TRIGGER IF NOT EXISTS todo_create_owner_insert AFTER INSERT ON accounts BEGIN
        INSERT INTO todo_create_admission(account_id,epoch) VALUES(NEW.id,NEW.epoch+1); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS todo_create_owner_change
        AFTER UPDATE OF owner,number,provider_account,sms_provider,enabled,provisioned ON accounts
        WHEN OLD.owner IS NOT NEW.owner OR OLD.number IS NOT NEW.number
            OR OLD.provider_account IS NOT NEW.provider_account OR OLD.sms_provider IS NOT NEW.sms_provider
            OR OLD.enabled IS NOT NEW.enabled OR OLD.provisioned IS NOT NEW.provisioned
        BEGIN
            UPDATE todo_create_admission SET epoch=epoch+1 WHERE account_id=NEW.id;
            UPDATE tasks SET state=CASE WHEN stage='issuing' THEN 'uncertain' ELSE 'cancelled' END,
                error='todo-create-route-changed',lease=NULL,lease_until=NULL
                WHERE account_id=NEW.id AND kind='action' AND json_extract(args,'$.name')='microsoft.todo.task.create'
                AND state IN ('proposed','waiting','running');
        END""")


def _row(db, account_id):
    return db.execute(
        "SELECT a.epoch AS owner_epoch,w.epoch AS admission_epoch,w.revision,w.event,w.published_epoch "
        "FROM todo_create_admission w JOIN accounts a ON a.id=w.account_id "
        "WHERE w.account_id=? AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local'",
        (account_id,),
    ).fetchone()


def current_fence(store, account_id):
    with store.read_db() as db:
        row = _row(db, account_id)
        return (
            CreateAdmissionFence(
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
            "UPDATE todo_create_admission SET epoch=?,published_epoch=?,revision=?,event=? WHERE account_id=?",
            (expected_epoch + 1, expected_epoch + 1, revision, event, account_id),
        )
        store._advance_read_context(db, account_id)
        # Explicitly retire only this write namespace. Never retry or describe
        # an operation already crossing the dispatch boundary as cancelled.
        db.execute(
            "UPDATE tasks SET state=CASE WHEN stage='issuing' THEN 'uncertain' ELSE 'cancelled' END, "
            "error='todo-create-connection-changed',lease=NULL,lease_until=NULL "
            "WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')=? "
            "AND state IN ('proposed','waiting','running')",
            (account_id, CREATE),
        )
        return expected_epoch + 1

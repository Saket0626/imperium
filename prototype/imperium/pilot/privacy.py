"""Local content lifecycle. Erasure tombstones stop replay and late restoration.

No provider request occurs here. External effects and independently held backups
are not deleted. Uncertain effects retain reconciliation payloads until resolved.
"""

from contextlib import closing
import json
import re
import sqlite3
from pathlib import Path

from .contracts import ProviderError
from .store import encode, identity
from .work_status import google_write_rate_limited


SCHEMA = """
CREATE TABLE IF NOT EXISTS privacy_jobs (
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), scope TEXT NOT NULL,
 state TEXT NOT NULL, updated REAL NOT NULL, result TEXT NOT NULL, UNIQUE(account_id,scope)
);
CREATE TABLE IF NOT EXISTS privacy_items (
 job_id TEXT NOT NULL REFERENCES privacy_jobs(id), account_id TEXT NOT NULL,
 item_id TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY(job_id,item_id,kind)
);
CREATE INDEX IF NOT EXISTS privacy_item_lookup ON privacy_items(account_id,item_id);
CREATE TABLE IF NOT EXISTS privacy_provider_items (
 job_id TEXT NOT NULL REFERENCES privacy_jobs(id), operation_id TEXT NOT NULL,
 PRIMARY KEY(job_id,operation_id)
);
CREATE TABLE IF NOT EXISTS google_disconnects (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), revision INTEGER NOT NULL,
 cached_reads_cleared INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS canvas_connections (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), revision INTEGER NOT NULL,
 epoch INTEGER NOT NULL, event TEXT NOT NULL CHECK(event IN ('connected','revoked','retired'))
);
CREATE TABLE IF NOT EXISTS external_read_connections (
 namespace TEXT NOT NULL, account_id TEXT NOT NULL REFERENCES accounts(id), revision INTEGER NOT NULL,
 epoch INTEGER NOT NULL, event TEXT NOT NULL CHECK(event IN ('connected','revoked','retired')),
 PRIMARY KEY(namespace,account_id)
);
CREATE TABLE IF NOT EXISTS external_read_admissions (
 namespace TEXT NOT NULL, account_id TEXT NOT NULL REFERENCES accounts(id),
 epoch INTEGER NOT NULL CHECK(typeof(epoch)='integer' AND epoch>=0),
 PRIMARY KEY(namespace,account_id)
);
CREATE TABLE IF NOT EXISTS external_read_namespaces (
 namespace TEXT PRIMARY KEY NOT NULL
);
"""

# The existing cached_reads_cleared integer stores the cleanup version.
GOOGLE_REPLY_CACHE_VERSION = 4


def blocked(db, account_id, item_id):
    return bool(
        db.execute(
            "SELECT 1 FROM privacy_items WHERE account_id=? AND item_id=? LIMIT 1", (account_id, item_id)
        ).fetchone()
    )


def _table(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def compact(path):
    """Remove freed-page/WAL copies in current SQLite files; never force readers off.

    This is not a guarantee about SSD remapping, OS snapshots or independent backups.
    A busy reader leaves an honest resumable cleanup state.
    """
    db = sqlite3.connect(path, timeout=0.25, isolation_level=None)
    try:
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            return False
        db.execute("VACUUM")
        return db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
    except sqlite3.Error:
        return False
    finally:
        db.close()


def _voice_clear(db, account_id, event_ids):
    for table in ("local_voice_turns", "voice_bridge_turns"):
        if _table(db, table):
            for event_id in event_ids:
                db.execute(
                    f"UPDATE {table} SET reply=NULL,state='interrupted' WHERE account_id=? AND event_id=?",
                    (account_id, event_id),
                )


def _clear_legacy_phone_replies(store, account_id, turns):
    if not turns:
        return True
    from .voice import voice_journal_path

    for provider in ("twilio", "bandwidth"):
        path = voice_journal_path(Path(store.path).parent, account_id, provider)
        try:
            if not path.exists():
                continue
            with (
                closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", timeout=0.25, uri=True)) as db,
                db,
            ):
                db.execute("PRAGMA secure_delete=ON")
                db.executemany(
                    "UPDATE voice_turns SET reply=NULL WHERE call_sid=? AND sequence=? AND reply IS NOT NULL",
                    turns,
                )
            if not compact(path):
                return False
        except (OSError, sqlite3.Error):
            return False
    return True


def _collect(db, account_id, context, job_id, exempt):
    db.executemany(
        "INSERT OR IGNORE INTO privacy_items VALUES(?,?,?,'event')",
        (
            (job_id, account_id, row[0])
            for row in db.execute(
                "SELECT event_id FROM company_turns WHERE account_id=? AND context=?", (account_id, context)
            )
            if row[0] not in exempt
        ),
    )
    # Older revisions could copy a home proposal into an ordinary turn. Follow
    # the exact target and replacement edges. Ambiguity holds select no owner payload.
    db.execute(
        """WITH RECURSIVE copy_links(source_kind,source_id,kind,id) AS MATERIALIZED (
            SELECT 'event',id,'task',id FROM tasks WHERE account_id=:account
            UNION ALL SELECT 'task',parent,'task',id FROM tasks
                  WHERE account_id=:account AND parent IS NOT NULL
            UNION ALL SELECT 'task',target_id,'revision',id FROM action_revisions
                  WHERE account_id=:account AND target_id IS NOT NULL
            UNION ALL SELECT 'revision',id,'task',replacement_id FROM action_revisions
                  WHERE account_id=:account AND replacement_id IS NOT NULL
            UNION ALL SELECT 'revision',id,'event',event_id FROM action_revisions WHERE account_id=:account
            UNION ALL SELECT 'revision',revision_id,'event',event_id FROM revision_turns WHERE account_id=:account
            UNION ALL SELECT 'event',json_extract(args,'$.event_id'),'task',id FROM tasks
                  WHERE account_id=:account AND kind='conversation'
            UNION ALL SELECT 'revision',json_extract(args,'$.revision_id'),'task',id FROM tasks
                  WHERE account_id=:account AND kind='revision_reconcile'
        ), scoped(kind,id) AS (
            SELECT kind,item_id FROM privacy_items WHERE job_id=:job AND account_id=:account
            UNION SELECT 'task',review_id FROM home_drafts
                  WHERE account_id=:account AND context=:context AND review_id IS NOT NULL
            UNION SELECT c.kind,c.id FROM scoped s JOIN copy_links c ON c.source_kind=s.kind AND c.source_id=s.id
        ) INSERT OR IGNORE INTO privacy_items SELECT :job,:account,id,kind FROM scoped""",
        {"job": job_id, "account": account_id, "context": context},
    )
    return [
        row[0]
        for row in db.execute(
            "SELECT item_id FROM privacy_items WHERE job_id=? AND account_id=? AND kind='event'",
            (job_id, account_id),
        )
    ]


def request_in_db(store, db, account_id, context, event_id):
    """Authenticated owner text intake fences dispatch before any worker wait."""
    job_id = identity(account_id, "company-content-erasure", context)
    if _table(db, "company_controls"):
        from .company_controls import stop

        stop(db, account_id, context, source=event_id, now=store.clock())
    db.execute(
        "INSERT INTO privacy_jobs VALUES(?,?,?,'requested',?,'{}') ON CONFLICT(id) DO UPDATE SET "
        "state='requested',updated=excluded.updated",
        (job_id, account_id, "company:" + job_id, store.clock()),
    )
    _collect(db, account_id, context, job_id, {event_id, identity(account_id, "conversation", event_id)})
    db.execute(
        "UPDATE tasks SET state=CASE WHEN stage='issuing' AND rcs_submit_phase IS NOT 'reserved' "
        "THEN 'uncertain' ELSE 'cancelled' END,"
        "approved_until=NULL,lease=NULL,error='erasure-requested' WHERE account_id=? AND id IN "
        "(SELECT item_id FROM privacy_items WHERE job_id=? AND kind='task') AND state IN ('proposed','waiting','running')",
        (account_id, job_id),
    )
    db.execute(
        "UPDATE company_state SET enabled=0,generation=generation+1,selected_at=MAX(COALESCE(selected_at,0),?) "
        "WHERE account_id=?",
        (store.clock(), account_id),
    )
    db.execute(
        "UPDATE company_turns SET command='erase',generation=(SELECT generation FROM company_state WHERE account_id=?) "
        "WHERE account_id=? AND event_id=?",
        (account_id, account_id, event_id),
    )


def erase_company(
    store, account_id, context, *, token_store=None, event_id=None, current=None, resume_job=None
):
    """Trusted local owner management, or a current authenticated Company erase turn.

    The permanent item fence commits before cross-database cleanup. Repeating the
    command resumes cleanup; it never dispatches/retries/reconciles an external write.
    """
    if resume_job:
        if event_id or not isinstance(resume_job, str) or not re.fullmatch(r"[a-f0-9]{32}", resume_job):
            raise ValueError("invalid-erasure-job")
        job_id = resume_job
    else:
        if not isinstance(context, str) or not re.fullmatch(r"[a-z0-9_-]{1,32}", context):
            raise ValueError("invalid-company-context")
        job_id = identity(account_id, "company-content-erasure", context)
    scope_id = "company:" + job_id
    exempt = {event_id, identity(account_id, "conversation", event_id)} if event_id else set()
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("PRAGMA secure_delete=ON")
        if resume_job:
            job = db.execute(
                "SELECT state,result FROM privacy_jobs WHERE id=? AND account_id=?", (job_id, account_id)
            ).fetchone()
            if not job:
                raise ValueError("erasure-job-not-found")
            context = scope_id
            if job["state"] == "requested":
                # Intake has fenced the original context but has yet to erase its label.
                candidates = db.execute(
                    "SELECT c.context FROM company_turns c JOIN privacy_items i "
                    "ON i.account_id=c.account_id AND i.item_id=c.event_id WHERE i.job_id=? "
                    "UNION SELECT context FROM company_state WHERE account_id=?",
                    (job_id, account_id),
                )
                context = next(
                    (
                        row[0]
                        for row in candidates
                        if identity(account_id, "company-content-erasure", row[0]) == job_id
                    ),
                    scope_id,
                )
            before = db.total_changes
            events = _collect(
                db, account_id, context if job["state"] == "requested" else None, job_id, exempt
            )
            if job["state"] == "complete" and db.total_changes == before:
                return json.loads(job["result"]) | {"state": "complete", "local_content_erased": True}
        account = db.execute("SELECT enabled FROM accounts WHERE id=?", (account_id,)).fetchone()
        if not account:
            raise ValueError("unknown-account")
        if event_id:
            binding = db.execute(
                "SELECT 1 FROM company_turns c JOIN messages m ON m.account_id=c.account_id "
                "AND m.event_id=c.event_id WHERE c.account_id=? AND c.event_id=? AND c.context=? "
                "AND m.role='user' AND lower(rtrim(trim(m.content),'.! '))='company erase'",
                (account_id, event_id, context),
            ).fetchone()
            if not binding or not account["enabled"] or not current or not current():
                raise ProviderError("erasure-owner-turn-expired")
        db.execute(
            "INSERT INTO privacy_jobs VALUES(?,?,?,'fenced',?,'{}') ON CONFLICT(id) DO UPDATE SET "
            "state='fenced',updated=excluded.updated",
            (job_id, account_id, scope_id, store.clock()),
        )
        if not resume_job:
            events = _collect(db, account_id, context, job_id, exempt)
        tasks = [
            dict(r)
            for r in db.execute(
                "SELECT t.* FROM tasks t JOIN privacy_items i ON i.item_id=t.id "
                "AND i.kind='task' WHERE i.job_id=?",
                (job_id,),
            )
        ]
        unsent_google = (
            token_store.unsent_operation_ids(
                account_id, [task["id"] for task in tasks if task["kind"] == "action"]
            )
            if token_store is not None
            else set()
        )
        unresolved = []
        for task in tasks:
            args = json.loads(task["args"])
            connected = task["kind"] == "action" and args.get("name", "").startswith(("gmail.", "calendar."))
            mutation = args.get("name") in {"gmail.send", "gmail.reply", "calendar.create", "calendar.update"}
            google_unsent = (
                connected and mutation and task["id"] in unsent_google and task["state"] != "submitted"
            )
            unsent = (
                task["rcs_submit_phase"] == "reserved" or google_unsent or google_write_rate_limited(task)
            )
            # A connector failure after issuing can still have an external effect.
            issued_without_outcome = task["stage"] == "issuing" and (
                task["state"] in {"running", "waiting", "submitted"}
                or connected
                and task["state"] == "failed"
            )
            unknown = (
                (mutation or task["kind"] == "sms")
                and not unsent
                and (task["state"] == "uncertain" or issued_without_outcome)
            )
            if (
                connected
                and mutation
                and (google_unsent or task["stage"] == "issuing" or task["state"] == "verified")
            ):
                db.execute("INSERT OR IGNORE INTO privacy_provider_items VALUES(?,?)", (job_id, task["id"]))
            if not unknown or connected:
                db.execute(
                    "UPDATE activity SET detail='{}' WHERE account_id=? AND task_id=?",
                    (account_id, task["id"]),
                )
            if unknown:
                unresolved.append(task["id"])
                # Preserve only the unresolved operation's recovery payload; its dispatch is fenced.
                db.execute(
                    "UPDATE tasks SET state='uncertain',approved_until=NULL,approval_binding=NULL,lease=NULL,"
                    "result=CASE WHEN kind='action' THEN NULL ELSE result END,"
                    "error='erasure-awaiting-reconciliation' WHERE id=?",
                    (task["id"],),
                )
                continue
            state = task["state"]
            if state in {"proposed", "waiting", "running"} or (state == "uncertain" and unsent):
                state = "cancelled"
            db.execute(
                "UPDATE tasks SET args=?,result=?,state=?,stage='erased',approved_until=NULL,approval_binding=NULL,"
                "action_digest=NULL,"
                "lease=NULL,native_message_id=NULL,error='content-erased' WHERE id=?",
                (
                    encode({"content_erased": True}),
                    encode({"content_erased": True, "previous_state": task["state"]}),
                    state,
                    task["id"],
                ),
            )
            db.execute(
                "UPDATE schedules SET args='{}',enabled=0 WHERE account_id=? AND id=?",
                (account_id, task["id"]),
            )
        db.execute(
            "DELETE FROM messages WHERE account_id=? AND event_id IN (SELECT item_id FROM privacy_items WHERE job_id=?)",
            (account_id, job_id),
        )
        db.execute("DELETE FROM company_facts WHERE account_id=? AND context=?", (account_id, context))
        db.execute("DELETE FROM home_drafts WHERE account_id=? AND context=?", (account_id, context))
        db.execute("DELETE FROM studio_offline_handoff WHERE account_id=? AND context=?", (account_id, context))
        db.execute("DELETE FROM studio_company_routine WHERE account_id=? AND context=?", (account_id, context))
        db.execute("DELETE FROM studio_company_reflection WHERE account_id=? AND context=?", (account_id, context))
        if _table(db, "company_controls"):
            db.execute("DELETE FROM company_controls WHERE account_id=? AND context=?", (account_id, context))
        db.execute(
            "DELETE FROM owner_action_links WHERE account_id=? AND (event_id IN "
            "(SELECT item_id FROM privacy_items WHERE job_id=?) OR action_id IN "
            "(SELECT item_id FROM privacy_items WHERE job_id=?))",
            (account_id, job_id, job_id),
        )
        db.execute(
            "UPDATE action_revisions SET state='context-cleared' WHERE account_id=? AND target_id IN "
            "(SELECT item_id FROM privacy_items WHERE job_id=?)",
            (account_id, job_id),
        )
        db.execute(
            "DELETE FROM revision_focus WHERE account_id=? AND revision_id IN "
            "(SELECT id FROM action_revisions WHERE account_id=? AND state='context-cleared')",
            (account_id, account_id),
        )
        _voice_clear(db, account_id, events)
        db.execute(
            "UPDATE company_state SET enabled=0,generation=generation+1 WHERE account_id=? AND context=?",
            (account_id, context),
        )
        for item in exempt:
            db.execute(
                "UPDATE company_turns SET generation=(SELECT generation FROM company_state WHERE account_id=?) "
                "WHERE account_id=? AND event_id=?",
                (account_id, account_id, item),
            )
        db.execute(
            "UPDATE company_turns SET context=? WHERE account_id=? AND context=?",
            (scope_id, account_id, context),
        )
        db.execute(
            "UPDATE company_state SET context='personal',muted=0,link='unknown' WHERE account_id=? AND context=? AND enabled=0",
            (account_id, context),
        )
        result = {
            "job_id": job_id,
            "scope": scope_id,
            "unresolved_tasks": unresolved,
            "retained": "opaque deduplication/operation IDs, states, digests and erasure metadata; external copies/backups excluded",
        }
        state = "awaiting-reconciliation" if unresolved else "provider-purge-pending"
        db.execute(
            "UPDATE privacy_jobs SET state=?,result=?,updated=? WHERE id=?",
            (state, encode(result), store.clock(), job_id),
        )
        operation_ids = [
            r[0]
            for r in db.execute("SELECT operation_id FROM privacy_provider_items WHERE job_id=?", (job_id,))
        ]
        phone_turns = (
            db.execute(
                "SELECT DISTINCT e.call_sid,e.sequence FROM voice_events e JOIN privacy_items i "
                "ON i.account_id=e.account_id AND i.item_id=e.event_id WHERE i.job_id=? AND e.account_id=?",
                (job_id, account_id),
            ).fetchall()
            if _table(db, "voice_events")
            else []
        )
    if unresolved:
        return result | {"state": "awaiting-reconciliation", "local_content_erased": False}
    if operation_ids and token_store is None:
        return result | {"state": "provider-purge-pending", "local_content_erased": False}
    if operation_ids:
        try:
            token_store.erase_operations(account_id, operation_ids)
        except Exception:
            return result | {"state": "provider-purge-pending", "local_content_erased": False}
    paths = [store.path] + ([token_store.path] if operation_ids else [])
    if not _clear_legacy_phone_replies(store, account_id, phone_turns) or not all(
        compact(path) for path in paths
    ):
        with store.db() as db:
            db.execute(
                "UPDATE privacy_jobs SET state='storage-cleanup-pending',updated=? WHERE id=?",
                (store.clock(), job_id),
            )
        return result | {"state": "storage-cleanup-pending", "local_content_erased": False}
    with store.db() as db:
        db.execute("UPDATE privacy_jobs SET state='complete',updated=? WHERE id=?", (store.clock(), job_id))
    return result | {"state": "complete", "local_content_erased": True}


def google_reply_current(db, tokens, account_id):
    """Fence an output while a local disconnect is still being applied."""
    if tokens is None:
        return True
    try:
        revision = tokens.revoked_revision(account_id, timeout=0)
        if revision is None:
            return True
        row = db.execute(
            "SELECT revision,cached_reads_cleared FROM google_disconnects WHERE account_id=?",
            (account_id,),
        ).fetchone()
        return bool(
            row and row["revision"] >= revision and row["cached_reads_cleared"] >= GOOGLE_REPLY_CACHE_VERSION
        )
    except sqlite3.OperationalError:
        return False


def require_google_reply_current(db, tokens, account_id):
    if not google_reply_current(db, tokens, account_id):
        raise ProviderError("google-reply-pending", retryable=True)


def _external_read_reply_current(saved, manager, account_id):
    """Fence stale and staged grants before connected text leaves the journal."""
    try:
        if manager is None:
            return saved is None or saved["event"] in {"revoked", "retired"}
        status = manager.status(account_id)
        if saved is None:
            return status.get("revision") == 0 and status.get("connected") is False
        if status.get("revision") != saved["revision"]:
            return False
        if saved["event"] in {"revoked", "retired"}:
            return status.get("connected") is False
        return (
            status.get("connected") is True and status.get("epoch") == saved["epoch"] == saved["live_epoch"]
        )
    except (ProviderError, sqlite3.Error, OSError, ValueError, TypeError):
        return False


def canvas_reply_current(db, manager, account_id):
    saved = db.execute(
        "SELECT c.revision,c.event,c.epoch,a.epoch AS live_epoch FROM canvas_connections c "
        "LEFT JOIN external_read_admissions a ON a.account_id=c.account_id AND a.namespace='canvas' "
        "WHERE c.account_id=?",
        (account_id,),
    ).fetchone()
    return _external_read_reply_current(saved, manager, account_id)


def external_read_reply_current(db, managers, account_id):
    managers = managers or {}
    rows = {
        row["namespace"]: row
        for row in db.execute(
            "SELECT c.namespace,c.revision,c.event,c.epoch,a.epoch AS live_epoch FROM external_read_connections c "
            "LEFT JOIN external_read_admissions a ON a.account_id=c.account_id AND a.namespace=c.namespace "
            "WHERE c.account_id=?",
            (account_id,),
        )
    }
    return all(
        _external_read_reply_current(rows.get(namespace), managers.get(namespace), account_id)
        for namespace in rows.keys() | managers.keys()
    )


def require_external_read_reply_current(db, managers, account_id):
    if not external_read_reply_current(db, managers, account_id):
        raise ProviderError("external-read-reply-pending", retryable=True)


def require_canvas_reply_current(db, manager, account_id):
    if not canvas_reply_current(db, manager, account_id):
        raise ProviderError("canvas-reply-pending", retryable=True)


def reserved_sms_retired(db, store, tokens, task, *, canvas_manager=None, external_read_managers=None):
    """Recheck contact and work state in the transaction for a reserved text."""
    from .policy import contact_decision
    from .presence import current_db

    if not current_db(db, task["account_id"], task["id"]):
        raise ProviderError("contact-revoked")

    now = store.clock()
    row = db.execute(
        "SELECT a.preferences,a.timezone,t.expires,t.sms_review_action FROM tasks t "
        "JOIN accounts a ON a.id=t.account_id WHERE t.id=?",
        (task["id"],),
    ).fetchone()
    if row["expires"] <= now:
        raise ProviderError("contact-revoked")
    preferences = json.loads(row["preferences"])
    args = task["args"]
    if checkin := args.get("company_checkin"):
        from .company_controls import dispatch_allowed

        if not dispatch_allowed(
            db,
            task["account_id"],
            checkin,
            now,
            preferences,
            messages_binding=args.get("messages_binding"),
        ):
            raise ProviderError("contact-revoked")
    decision = contact_decision(
        preferences, now, channel="sms", urgency=task["urgency"], category=task["category"]
    )
    if not decision["allowed"]:
        raise ProviderError("contact-policy-changed")
    require_google_reply_current(db, tokens, task["account_id"])
    require_canvas_reply_current(db, canvas_manager, task["account_id"])
    require_external_read_reply_current(db, external_read_managers, task["account_id"])
    if problem := store.review_notice_problem(db, task, row["sms_review_action"]):
        raise ProviderError(problem, retryable=problem == "review-held-for-correction")
    if not store.work_notice_current(db, task):
        raise ProviderError("work-notice-stale")
    if store._retire_stale_briefing(db, task, preferences, before_post=True):
        return "briefing-reply-retired"
    if store._retire_stale_status(db, task, row, before_post=True):
        return "status-reply-retired"
    return None


def require_sms_submission(
    store, tokens, task, *, bandwidth_request=False, canvas_manager=None, external_read_managers=None
):
    """Recheck an already reserved SMS before giving its payload to a transport."""
    try:
        with store.db(timeout=0.5) as db:
            db.execute("BEGIN IMMEDIATE")
            if not store.current(task, _db=db):
                raise ProviderError("contact-revoked")
            retired = reserved_sms_retired(
                db,
                store,
                tokens,
                task,
                canvas_manager=canvas_manager,
                external_read_managers=external_read_managers,
            )
            if bandwidth_request and not retired and not store.authorize_bandwidth_request(db, task):
                retired = "bandwidth-pacing-deferred"
    except sqlite3.OperationalError:
        raise ProviderError("sms-dispatch-unavailable", retryable=True) from None
    if retired:
        raise ProviderError(retired)


def clear_google_reply_caches(db, account_id, *, old_epochs_only=False):
    """Clear connected receipts and cached replies from the retired working context."""
    db.execute("PRAGMA secure_delete=ON")
    db.execute(
        """WITH reads(id) AS MATERIALIZED (
            SELECT id FROM tasks
            WHERE account_id=:account
            AND (NOT :old_epochs_only OR epoch<(SELECT epoch FROM accounts WHERE id=:account))
            AND (
                (kind='action' AND json_extract(args,'$.name') IN
                    ('gmail.read','gmail.search','calendar.list','calendar.availability','briefing.prepare'))
                OR (kind='revision_reconcile' AND json_type(result,'$.calendar_snapshot')='object')
                OR (kind='briefing' AND EXISTS (
                    SELECT 1 FROM json_each(tasks.result,'$.sources') AS source
                    WHERE CASE WHEN source.type='object' THEN
                        json_extract(source.value,'$.category')='meetings'
                        OR (json_extract(source.value,'$.provider')='lead-journal'
                            AND json_extract(source.value,'$.uses_google')=1)
                    END
                ))
            )
        ), outputs(id) AS MATERIALIZED (
            SELECT id FROM reads
            UNION ALL SELECT id FROM tasks
            WHERE account_id=:account AND kind='conversation'
            AND json_extract(result,'$.presentation.work_status.task_id') IN (SELECT id FROM reads)
        )
        UPDATE tasks SET
            result=CASE WHEN kind='sms' THEN result ELSE NULL END,
            args=CASE WHEN kind='sms' THEN json_remove(args,'$.body','$.read_receipt_digest') ELSE args END
        WHERE account_id=:account AND (
            id IN (SELECT id FROM outputs) OR
            (kind='sms' AND parent IN (SELECT id FROM outputs)
              AND (json_type(args,'$.body') IS NOT NULL OR json_type(args,'$.read_receipt_digest') IS NOT NULL))
        )""",
        {"account": account_id, "old_epochs_only": int(old_epochs_only)},
    )
    # An ordinary reply may paraphrase an imported fact or a previous paraphrase.
    # These older rows have no per-reply source attribution. The account epoch
    # scopes working copies without discarding the exact action or delivery journal.
    db.execute(
        """WITH retired(id) AS MATERIALIZED (
            SELECT t.id FROM tasks t JOIN accounts a ON a.id=t.account_id
            WHERE t.account_id=:account AND t.kind='conversation' AND t.epoch<a.epoch
            AND NOT EXISTS (
                SELECT 1 FROM company_turns c WHERE c.account_id=t.account_id
                AND c.event_id IN (t.id,json_extract(t.args,'$.event_id'))
            )
        )
        UPDATE tasks SET
            args=CASE WHEN kind='sms' THEN json_remove(args,'$.body') ELSE args END,
            result=CASE WHEN kind='conversation' THEN json_remove(result,'$.reply') ELSE result END
        WHERE account_id=:account AND (
            (id IN (SELECT id FROM retired) AND json_type(result,'$.reply') IS NOT NULL)
            OR (kind='sms' AND parent IN (SELECT id FROM retired) AND json_type(args,'$.body') IS NOT NULL)
        )""",
        {"account": account_id},
    )
    db.execute(
        "UPDATE tasks SET result=json_remove(result,'$.presentation.calendar_offer_text_question') "
        "WHERE account_id=? AND kind='conversation' AND json_type(result,'$.presentation.calendar_offer_text_question')='object' "
        "AND (?=0 OR epoch<(SELECT epoch FROM accounts WHERE id=?))",
        (account_id, int(old_epochs_only), account_id),
    )
    if _table(db, "calendar_offer_conversation_receipts"):
        db.execute(
            "DELETE FROM calendar_offer_conversation_receipts WHERE account_id=? "
            "AND (?=0 OR epoch<(SELECT epoch FROM accounts WHERE id=?))",
            (account_id, int(old_epochs_only), account_id),
        )
    if _table(db, "lead_actions"):
        db.execute(
            """UPDATE lead_actions SET availability=NULL
            WHERE account_id=:account AND availability IS NOT NULL AND (
                NOT :old_epochs_only OR EXISTS (
                    SELECT 1 FROM tasks AS t JOIN accounts AS a ON a.id=t.account_id
                    WHERE t.id=lead_actions.task_id AND t.account_id=:account AND t.epoch<a.epoch
                )
            )""",
            {"account": account_id, "old_epochs_only": int(old_epochs_only)},
        )


def repair_google_reply_caches(db):
    """Apply newer cleanup to retired epochs identified by the main journal."""
    accounts = db.execute(
        "SELECT account_id FROM google_disconnects WHERE cached_reads_cleared<? "
        "UNION SELECT account_id FROM google_connection_changes",
        (GOOGLE_REPLY_CACHE_VERSION,),
    ).fetchall()
    for (account_id,) in accounts:
        clear_google_reply_caches(db, account_id, old_epochs_only=True)
        db.execute(
            "UPDATE google_disconnects SET cached_reads_cleared=? WHERE account_id=? AND cached_reads_cleared<?",
            (GOOGLE_REPLY_CACHE_VERSION, account_id, GOOGLE_REPLY_CACHE_VERSION),
        )


def disconnect_in_db(store, db, account_id):
    """Forget imported working context; retain explicitly owner-saved facts.

    The existing account epoch fences pending/running requests and speech. Encrypted
    mutation journals remain for duplicate prevention, not fresh fact retrieval.
    """
    from .calendar_plan import clear_handoff_questions

    db.execute("PRAGMA secure_delete=ON")
    clear_handoff_questions(db, account_id)
    db.execute(
        "DELETE FROM messages WHERE account_id=? AND NOT EXISTS "
        "(SELECT 1 FROM company_turns c WHERE c.account_id=messages.account_id AND c.event_id=messages.event_id)",
        (account_id,),
    )
    db.execute(
        "DELETE FROM memories WHERE account_id=? AND (source LIKE 'gmail:%' OR source LIKE 'calendar:%' OR source='google')",
        (account_id,),
    )
    db.execute("DELETE FROM owner_action_links WHERE account_id=?", (account_id,))
    db.execute("DELETE FROM revision_focus WHERE account_id=?", (account_id,))
    db.execute(
        "UPDATE action_revisions SET state='context-cleared' WHERE account_id=? AND state!='replacement-proposed'",
        (account_id,),
    )
    # Cancel old leases. Operations that could have reached the provider stay uncertain.
    db.execute(
        "UPDATE tasks SET state=CASE WHEN stage='issuing' AND rcs_submit_phase IS NOT 'reserved' "
        "THEN 'uncertain' ELSE 'cancelled' END,"
        "approved_until=NULL,lease=NULL,error='google-disconnected' WHERE account_id=? "
        "AND state IN ('proposed','waiting','running')",
        (account_id,),
    )
    clear_google_reply_caches(db, account_id)
    if _table(db, "lead_records"):
        imported = [
            r[0]
            for r in db.execute(
                "SELECT id FROM lead_records WHERE account_id=? AND source='gmail'", (account_id,)
            )
        ]
        for lead_id in imported:
            db.execute("DELETE FROM lead_actions WHERE account_id=? AND lead_id=?", (account_id, lead_id))
            db.execute("DELETE FROM lead_records WHERE account_id=? AND id=?", (account_id, lead_id))
    if _table(db, "local_voice_sessions"):
        db.execute("UPDATE local_voice_sessions SET expires=0 WHERE account_id=?", (account_id,))
        db.execute("UPDATE local_voice_turns SET reply=NULL WHERE account_id=?", (account_id,))
    if _table(db, "voice_sessions"):
        db.execute("UPDATE voice_sessions SET expires=0 WHERE account_id=?", (account_id,))
        db.execute("UPDATE voice_bridge_turns SET reply=NULL WHERE account_id=?", (account_id,))


def clear_canvas_context(db, account_id):
    return clear_external_read_context(db, account_id, "canvas")


def clear_external_read_context(db, account_id, namespace):
    """Retire one read provider's working copies and old ordinary-context outputs.

    The account context/task epoch is advanced by the caller first, or was
    already fenced by the owner route change. Other providers' grants and
    independently verified outcome rows remain intact; ordinary
    conversation copies are retired because older paraphrases lack provenance.
    """
    from .calendar_plan import clear_handoff_questions
    from .read_providers import BY_NAMESPACE

    spec = BY_NAMESPACE.get(namespace)
    if spec is None:
        raise ValueError("unknown-read-provider")
    params = {
        "account": account_id,
        "operations": encode(sorted(spec.operations)),
        "sources": encode(spec.sources),
        "prefixes": encode(spec.source_prefixes),
        "error": spec.error_prefix + "-context-changed",
    }

    db.execute("PRAGMA secure_delete=ON")
    clear_handoff_questions(db, account_id)
    db.execute(
        "DELETE FROM messages WHERE account_id=? AND NOT EXISTS(SELECT 1 FROM company_turns c "
        "WHERE c.account_id=messages.account_id AND c.event_id=messages.event_id)",
        (account_id,),
    )
    db.execute(
        "DELETE FROM memories WHERE account_id=:account AND (source IN (SELECT value FROM json_each(:sources)) "
        "OR EXISTS(SELECT 1 FROM json_each(:prefixes) WHERE source LIKE value))",
        params,
    )
    db.execute(
        "DELETE FROM owner_action_links WHERE account_id=:account AND action_id IN (SELECT id FROM tasks "
        "WHERE account_id=:account AND kind='action' AND json_extract(args,'$.name') IN (SELECT value FROM json_each(:operations)))",
        params,
    )
    db.execute("DELETE FROM revision_focus WHERE account_id=?", (account_id,))
    db.execute(
        "UPDATE action_revisions SET state='context-cleared' WHERE account_id=? AND state!='replacement-proposed'",
        (account_id,),
    )
    db.execute(
        "UPDATE tasks SET state=CASE WHEN stage='issuing' AND rcs_submit_phase IS NOT 'reserved' "
        "THEN 'uncertain' ELSE 'cancelled' END,approved_until=NULL,lease=NULL,error=:error "
        "WHERE account_id=:account AND state IN ('proposed','waiting','running')",
        params,
    )
    if namespace=="google-tasks-read":
        # An unverified task-derived reminder is only a pending imported
        # draft; revoke retires it and its literal copy. A verified
        # separately-approved local reminder keeps its owner-adopted record,
        # subject to the existing old-epoch lifecycle fence.
        db.execute("UPDATE tasks SET args=json_remove(args,'$.arguments'),action_digest=NULL,result=NULL WHERE account_id=? AND kind='action' AND json_extract(args,'$.name')='reminder.create' AND json_type(args,'$.task_reminder_source')='object' AND state!='verified'",(account_id,))
    # Read providers have no mutation journal to preserve: discard imported
    # results, exact object IDs and fingerprints; retain operation/attempt state.
    db.execute(
        "UPDATE tasks SET result=NULL,action_digest=NULL,args=json_remove(args,'$.arguments') "
        "WHERE account_id=:account AND kind='action' AND json_extract(args,'$.name') IN (SELECT value FROM json_each(:operations))",
        params,
    )
    db.execute(
        """WITH retired(id) AS MATERIALIZED (
        SELECT t.id FROM tasks t JOIN accounts a ON a.id=t.account_id
        WHERE t.account_id=:account AND
        (t.kind='action' AND json_extract(t.args,'$.name') IN (SELECT value FROM json_each(:operations))
         OR t.kind='conversation' AND NOT EXISTS(SELECT 1 FROM company_turns c
            WHERE c.account_id=t.account_id AND c.event_id IN(t.id,json_extract(t.args,'$.event_id')))))
        UPDATE tasks SET args=CASE WHEN kind='sms' THEN json_remove(args,'$.body','$.read_receipt_digest') ELSE args END,
        result=CASE WHEN kind='conversation' THEN json_remove(result,'$.reply') ELSE result END
        WHERE account_id=:account AND (kind='conversation' AND id IN(SELECT id FROM retired)
          OR kind='sms' AND parent IN(SELECT id FROM retired))""",
        params,
    )
    if _table(db, "local_voice_sessions"):
        db.execute("UPDATE local_voice_sessions SET expires=0 WHERE account_id=?", (account_id,))
        db.execute("UPDATE local_voice_turns SET reply=NULL WHERE account_id=?", (account_id,))
    if _table(db, "voice_sessions"):
        db.execute("UPDATE voice_sessions SET expires=0 WHERE account_id=?", (account_id,))
        db.execute("UPDATE voice_bridge_turns SET reply=NULL WHERE account_id=?", (account_id,))

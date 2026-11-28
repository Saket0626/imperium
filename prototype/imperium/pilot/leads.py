"""Account-bound lead facts and proposals, not a live CRM claim.

Only trusted owner management supplies configuration. Source content may
populate facts, never permissions. Writes use the shared action executor.
"""

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from email.utils import getaddresses
import json
import math
import re
import sqlite3
import time
from zoneinfo import ZoneInfo

from .contracts import Evidence, ProviderError
from .google import CAPABILITIES, _validate
from .receipts import verified_availability_window
from .store import APPROVAL_SECONDS, encode, identity


SCHEMA = """
CREATE TABLE IF NOT EXISTS lead_workflows (
 account_id TEXT NOT NULL REFERENCES accounts(id), id TEXT NOT NULL,
 revision INTEGER NOT NULL, config TEXT NOT NULL, PRIMARY KEY(account_id,id)
);
CREATE TABLE IF NOT EXISTS lead_records (
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), workflow_id TEXT NOT NULL,
 source TEXT NOT NULL, source_event TEXT NOT NULL, digest TEXT NOT NULL, fields TEXT NOT NULL,
 evidence TEXT NOT NULL, latest_evidence TEXT NOT NULL, qualification TEXT NOT NULL,
 stage TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
 UNIQUE(account_id,workflow_id,source,source_event)
);
CREATE TABLE IF NOT EXISTS lead_actions (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id), account_id TEXT NOT NULL, workflow_id TEXT NOT NULL,
 lead_id TEXT NOT NULL REFERENCES lead_records(id), request_id TEXT NOT NULL,
 revision INTEGER NOT NULL, kind TEXT NOT NULL, action TEXT NOT NULL, due REAL NOT NULL,
 availability TEXT, created REAL NOT NULL,
 UNIQUE(account_id,workflow_id,request_id)
);
CREATE TABLE IF NOT EXISTS owner_lead_tombstones (
 account_id TEXT NOT NULL REFERENCES accounts(id), lead_id TEXT NOT NULL,
 removed_at REAL NOT NULL, PRIMARY KEY(account_id,lead_id)
);
"""
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_{}|~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}\Z")
_FIELDS = {"name", "email", "company", "service", "need", "estimated_value", "currency", "subject"}
_CONFIG_KEYS = {
    "workflow_id",
    "enabled",
    "expires_at",
    "allowed_sources",
    "allowed_recipients",
    "allowed_calendars",
    "required_fields",
    "service_categories",
    "minimum_estimate",
    "gmail_query",
    "max_results",
    "availability_max_age",
}


def _text(value, maximum=2000):
    if type(value) is not str or not 1 <= len(value) <= maximum or any(ord(c) < 32 for c in value):
        raise ProviderError("invalid-lead-input")
    return value


def _email(value):
    if type(value) is not str or len(value) > 254 or not _EMAIL.fullmatch(value):
        raise ProviderError("invalid-lead-email")
    return value.casefold()


def _amount(value):
    if type(value) is not str or not re.fullmatch(r"\d{1,15}(?:\.\d{1,6})?", value):
        raise ProviderError("invalid-lead-estimate")
    return Decimal(value)


def _instant(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None or result.utcoffset() is None:
            raise ValueError()
        return result.timestamp()
    except (ValueError, TypeError, AttributeError):
        raise ProviderError("invalid-source-time") from None


def _config(config):
    if type(config) is not dict or set(config) - _CONFIG_KEYS:
        raise ProviderError("invalid-lead-config")
    value = {
        "workflow_id": "default",
        "enabled": True,
        "allowed_sources": ["owner"],
        "allowed_recipients": [],
        "allowed_calendars": [],
        "required_fields": ["email", "need"],
        "service_categories": [],
        "max_results": 5,
        "availability_max_age": 300,
        **config,
    }
    if (
        type(value["workflow_id"]) is not str
        or not _ID.fullmatch(value["workflow_id"])
        or type(value["enabled"]) is not bool
    ):
        raise ProviderError("invalid-lead-config")
    for field in (
        "allowed_sources",
        "allowed_recipients",
        "allowed_calendars",
        "required_fields",
        "service_categories",
    ):
        if type(value[field]) is not list or len(value[field]) > 100:
            raise ProviderError("invalid-lead-config")
        for item in value[field]:
            _text(item, 1024)
        if len(set(value[field])) != len(value[field]):
            raise ProviderError("invalid-lead-config")
    if set(value["allowed_sources"]) - {"owner", "gmail"} or set(value["required_fields"]) - _FIELDS:
        raise ProviderError("invalid-lead-config")
    value["allowed_recipients"] = [_email(address) for address in value["allowed_recipients"]]
    if type(value["max_results"]) is not int or not 1 <= value["max_results"] <= 10:
        raise ProviderError("invalid-lead-config")
    if type(value["availability_max_age"]) is not int or not 30 <= value["availability_max_age"] <= 3600:
        raise ProviderError("invalid-lead-config")
    if "expires_at" in value and (
        type(value["expires_at"]) not in (int, float) or not math.isfinite(value["expires_at"])
    ):
        raise ProviderError("invalid-lead-config")
    if "gmail_query" in value:
        _text(value["gmail_query"], 512)
    if "minimum_estimate" in value:
        minimum = value["minimum_estimate"]
        if type(minimum) is not dict or set(minimum) != {"amount", "currency"}:
            raise ProviderError("invalid-lead-config")
        _amount(minimum["amount"])
        if type(minimum["currency"]) is not str or not re.fullmatch(r"[A-Z]{3}", minimum["currency"]):
            raise ProviderError("invalid-lead-config")
    return value


def _scoped_permission(store, account_id, name, args):
    if not store.permitted(account_id, name, args):
        return False
    with store.db() as db:
        row = db.execute(
            "SELECT constraints_json FROM grants WHERE account_id=? AND capability=? AND expires>?",
            (account_id, name, store.clock()),
        ).fetchone()
    constraints = json.loads(row[0]) if row else {}
    required = {"to"} if name.startswith("gmail.") else {"calendar_id", "attendees"}
    return required <= set(constraints)


def _destination_allowed(config, name, args):
    if name in {"gmail.send", "gmail.reply"}:
        return _email(args.get("to")) in config["allowed_recipients"]
    if name in {"calendar.create", "calendar.update"}:
        attendees = args.get("attendees", [])
        return (
            args.get("calendar_id", "primary") in config["allowed_calendars"]
            and bool(attendees)
            and all(_email(item) in config["allowed_recipients"] for item in attendees)
        )
    return False


def _availability_scope(account_id, workflow_id, revision, epoch, lead_id):
    return {
        "account_id": account_id,
        "workflow_id": workflow_id,
        "config_revision": revision,
        "account_epoch": epoch,
        "lead_id": lead_id,
    }


def _availability_matches(evidence, args, now, max_age, *, scope):
    if (
        type(evidence) is not dict
        or evidence.get("verified") is not True
        or evidence.get("provider") != "google"
        or evidence.get("operation") != "calendar.availability"
    ):
        return False
    try:
        age = now - _instant(evidence["retrieved_at"])
        start, end = _instant(args["start"]), _instant(args["end"])
        data = evidence["data"]
        low, high = verified_availability_window(data)
        row = data["calendars"][args.get("calendar_id", "primary")]
        if (
            not 0 <= age <= max_age
            or data.get("lead_scope") != scope
            or not low.timestamp() <= start < end <= high.timestamp()
            or row.get("errors")
            or type(row.get("busy")) is not list
        ):
            return False
        for busy in row["busy"]:
            busy_start, busy_end = _instant(busy["start"]), _instant(busy["end"])
            if busy_start >= busy_end or (busy_start < end and busy_end > start):
                return False
        return True
    except (ProviderError, KeyError, TypeError, AttributeError, ValueError, OverflowError):
        return False


def workflow_dispatch_allowed(store, task):
    """Additional guard for Pilot._action_authorized at every provider boundary."""
    metadata = task.get("args", {}).get("lead_workflow")
    if metadata is None:
        return True
    try:
        if type(metadata) is not dict or set(metadata) != {
            "workflow_id",
            "lead_id",
            "config_revision",
            "request_id",
        }:
            return False
        with store.db() as db:
            action = db.execute(
                "SELECT * FROM lead_actions WHERE task_id=? AND account_id=?",
                (task["id"], task["account_id"]),
            ).fetchone()
            config_row = db.execute(
                "SELECT * FROM lead_workflows WHERE account_id=? AND id=?",
                (task["account_id"], metadata["workflow_id"]),
            ).fetchone()
        if action is None or config_row is None:
            return False
        if (
            action["workflow_id"] != metadata["workflow_id"]
            or action["lead_id"] != metadata["lead_id"]
            or action["request_id"] != metadata["request_id"]
            or action["revision"] != metadata["config_revision"]
            or action["revision"] != config_row["revision"]
        ):
            return False
        config = json.loads(config_row["config"])
        current = {key: task["args"][key] for key in ("name", "arguments")}
        if encode(current) != action["action"]:
            return False
        account, now = store.account(task["account_id"]), store.clock()
        if (
            not account["enabled"]
            or task["epoch"] != account["epoch"]
            or not config["enabled"]
            or now >= config.get("expires_at", float("inf"))
            or now < action["due"]
            or task["expires"] <= now
            or not _destination_allowed(config, current["name"], current["arguments"])
        ):
            return False
        if action["kind"] == "meeting":
            scope = _availability_scope(
                task["account_id"],
                action["workflow_id"],
                config_row["revision"],
                account["epoch"],
                action["lead_id"],
            )
            if not _availability_matches(
                json.loads(action["availability"]),
                current["arguments"],
                now,
                config["availability_max_age"],
                scope=scope,
            ):
                return False
        approved = task.get("approved_until") is not None and task["approved_until"] > now
        return approved or _scoped_permission(
            store, task["account_id"], current["name"], current["arguments"]
        )
    except (ValueError, KeyError, TypeError, ProviderError, sqlite3.DatabaseError):
        return False


def briefing_source(db, store, account_id, retrieved_at, *, include_google=True):
    """Report aggregate intake from current lead scopes over a fixed journal window."""
    from .privacy import _table

    if not _table(db, "lead_records"):
        return None
    at, now = _instant(retrieved_at), store.clock()
    google_current = include_google and store.google_connection_change(account_id, _db=db) is None
    scopes = [
        (row["id"], row["revision"], source)
        for row in db.execute(
            "SELECT id,revision,config FROM lead_workflows WHERE account_id=? "
            "AND json_extract(config,'$.enabled')=1 "
            "AND COALESCE(json_extract(config,'$.expires_at'),?)>? ORDER BY id",
            (account_id, now + 1, now),
        )
        for source in json.loads(row["config"])["allowed_sources"]
        if source == "owner" or (source == "gmail" and google_current)
    ]
    if not scopes:
        return None
    rows = db.execute(
        """SELECT r.id,r.source,r.source_event,json_extract(r.qualification,'$.status') AS qualification
        FROM lead_records r JOIN json_each(?) scope
            ON r.workflow_id=json_extract(scope.value,'$[0]') AND r.source=json_extract(scope.value,'$[2]')
        WHERE r.account_id=? AND r.created>? AND r.created<=?
          AND json_extract(r.evidence,'$.verified')=1
          AND json_extract(r.evidence,'$.external_id')=r.source_event
          AND json_extract(r.evidence,'$.provider')=CASE r.source WHEN 'gmail' THEN 'google' ELSE 'owner' END
          AND json_extract(r.evidence,'$.operation')=CASE r.source WHEN 'gmail' THEN 'gmail.read' ELSE 'lead.intake' END
        ORDER BY r.created DESC,r.id LIMIT 101""",
        (encode(scopes), account_id, at - 86400, at),
    ).fetchall()
    counts = {"qualified": 0, "needs_information": 0, "disqualified": 0}
    accepted = []
    google_used = False
    for row in rows[:100]:
        status, from_google = row["qualification"], row["source"] == "gmail"
        if status not in counts or (
            from_google
            and not store.permitted(account_id, "gmail.read", {"message_id": row["source_event"]}, _db=db)
        ):
            continue
        accepted.append((row["id"], status))
        counts[status] += 1
        google_used |= from_google
    if not accepted and not any(source == "owner" for _, _, source in scopes):
        return None
    coverage = "authorized owner and Gmail lead records" if google_used else "owner lead records"
    if len(rows) > 100:
        coverage += ", first 100 candidates"
    return {
        "category": "business",
        "provider": "lead-journal",
        "status": "ok",
        "retrieved_at": retrieved_at,
        "window_start": (datetime.fromisoformat(retrieved_at) - timedelta(days=1)).isoformat(),
        "coverage": coverage,
        "uses_google": google_used,
        "scope_digest": identity(account_id, scopes, accepted),
        "records": [{"kind": "lead_intake_counts", "total": len(accepted), **counts}],
    }


def _normalize_fields(fields):
    if type(fields) is not dict or set(fields) - _FIELDS:
        raise ProviderError("invalid-lead-fields")
    values = {key: _text(value, 2000 if key == "need" else 254) for key, value in fields.items()}
    if "email" in values:
        values["email"] = _email(values["email"])
    if "estimated_value" in values:
        _amount(values["estimated_value"])
    if "currency" in values and not re.fullmatch(r"[A-Z]{3}", values["currency"]):
        raise ProviderError("invalid-lead-estimate")
    return values


def _qualify(fields, evidence, config):
    missing = [name for name in config["required_fields"] if not fields.get(name)]
    reasons = []
    if evidence["provider"] == "google" and evidence["data"].get("coverage") != "complete":
        missing.append("complete-source-coverage")
    if config["service_categories"]:
        if not fields.get("service"):
            missing.append("service")
        elif fields["service"] not in config["service_categories"]:
            reasons.append("service-outside-configured-categories")
    minimum = config.get("minimum_estimate")
    if minimum:
        if not fields.get("estimated_value") or not fields.get("currency"):
            missing.append("estimate-and-currency")
        elif fields["currency"] != minimum["currency"]:
            missing.append("comparable-currency; no-exchange-rate-assumed")
        elif _amount(fields["estimated_value"]) < _amount(minimum["amount"]):
            reasons.append("estimate-below-configured-minimum")
    return {
        "status": "disqualified" if reasons else ("needs_information" if missing else "qualified"),
        "missing": sorted(set(missing)),
        "reasons": reasons,
        "automatic_rule_evaluation": True,
    }


def _record_intake(
    db, account_id, workflow_id, source, event_id, values, proof, qualification, now, *, allow_repeat
):
    digest = identity(source, event_id, values)
    lead_id = identity("lead", account_id, workflow_id, source, event_id)
    if owner_lead_tombstoned(db, account_id, lead_id):
        raise ProviderError("lead-record-removed")
    old = db.execute("SELECT digest FROM lead_records WHERE id=?", (lead_id,)).fetchone()
    if old:
        if not allow_repeat or old[0] != digest:
            raise ProviderError("lead-source-event-conflict")
        db.execute(
            "UPDATE lead_records SET latest_evidence=?,qualification=?,stage=CASE WHEN stage IN "
            "('qualified','disqualified','needs_information') THEN ? ELSE stage END,updated=? WHERE id=?",
            (encode(proof), encode(qualification), qualification["status"], now, lead_id),
        )
    else:
        db.execute(
            "INSERT INTO lead_records VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                lead_id,
                account_id,
                workflow_id,
                source,
                event_id,
                digest,
                encode(values),
                encode(proof),
                encode(proof),
                encode(qualification),
                qualification["status"],
                now,
                now,
            ),
        )
        db.execute(
            "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'lead-intake',?,?)",
            (
                account_id,
                encode({"lead_id": lead_id, "source": source, "event_id": event_id}),
                now,
            ),
        )
    return lead_id


OWNER_LEAD_TOMBSTONES = """CREATE TABLE IF NOT EXISTS owner_lead_tombstones (
 account_id TEXT NOT NULL REFERENCES accounts(id), lead_id TEXT NOT NULL,
 removed_at REAL NOT NULL, PRIMARY KEY(account_id,lead_id)
)"""


def owner_lead_tombstoned(db, account_id, lead_id):
    # Older initialized stores need no schema mutation just to inspect/intake.
    # The removal transaction installs its own tombstone table if necessary.
    return bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='owner_lead_tombstones'"
        ).fetchone()
    ) and bool(
        db.execute(
            "SELECT 1 FROM owner_lead_tombstones WHERE account_id=? AND lead_id=?", (account_id, lead_id)
        ).fetchone()
    )


def _record_reviewed_owner_intake(db, store, account_id, config, event_id, fields):
    """New owner-local reviewed intake inside the caller's fenced transaction.

    The Studio boundary verified active owner/session/config and consumes the
    exact preview. No existing source event is overwritten and no sync occurs.
    """
    if (
        not db.in_transaction
        or type(event_id) is not str
        or not re.fullmatch(r"studio-[a-f0-9]{32}", event_id)
    ):
        raise ProviderError("invalid-lead-source-event")
    values = _normalize_fields(fields)
    now = store.clock()
    if (
        not values
        or not config["enabled"]
        or "owner" not in config["allowed_sources"]
        or now >= config.get("expires_at", float("inf"))
    ):
        raise ProviderError("lead-workflow-disabled")
    from .store import utc

    proof = Evidence(
        "owner", "lead.intake", event_id, utc(now), {"source": "local-owner-input", "channel": "studio"}
    ).as_dict()
    qualification = _qualify(values, proof, config)
    _record_intake(
        db,
        account_id,
        config["workflow_id"],
        "owner",
        event_id,
        values,
        proof,
        qualification,
        now,
        allow_repeat=False,
    )
    return qualification["status"]


class LeadWorkflow:
    def __init__(self, store, account_id, config, connector_factory):
        self.store, self.account_id, self.connector_factory = store, account_id, connector_factory
        store.account(account_id)
        value = _config(config)
        self.workflow_id = value["workflow_id"]
        with store.db() as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT revision,config FROM lead_workflows WHERE account_id=? AND id=?",
                (account_id, self.workflow_id),
            ).fetchone()
            revision = old[0] if old and old[1] == encode(value) else (old[0] + 1 if old else 1)
            db.execute(
                "INSERT OR REPLACE INTO lead_workflows VALUES(?,?,?,?)",
                (account_id, self.workflow_id, revision, encode(value)),
            )

    @classmethod
    def load(cls, store, account_id, workflow_id, connector_factory=None):
        """Open current owner configuration without rewriting it or its revision."""
        store.account(account_id)
        if type(workflow_id) is not str or not _ID.fullmatch(workflow_id):
            raise ProviderError("invalid-lead-config")
        with store.db() as db:
            db.executescript(SCHEMA)
            row = db.execute(
                "SELECT config FROM lead_workflows WHERE account_id=? AND id=?",
                (account_id, workflow_id),
            ).fetchone()
        if row is None:
            raise ProviderError("lead-workflow-not-configured")
        if _config(json.loads(row[0]))["workflow_id"] != workflow_id:
            raise ProviderError("invalid-lead-config")
        instance = cls.__new__(cls)
        instance.store, instance.account_id = store, account_id
        instance.workflow_id, instance.connector_factory = workflow_id, connector_factory
        return instance

    def _current_config(self):
        with self.store.db() as db:
            row = db.execute(
                "SELECT revision,config FROM lead_workflows WHERE account_id=? AND id=?",
                (self.account_id, self.workflow_id),
            ).fetchone()
        if row is None:
            raise ProviderError("lead-workflow-not-configured")
        return row[0], json.loads(row[1])

    def _active(self, *, revision=None, epoch=None):
        account = self.store.account(self.account_id)
        version, config = self._current_config()
        return (
            bool(account["enabled"])
            and config["enabled"]
            and self.store.clock() < config.get("expires_at", float("inf"))
            and (revision is None or revision == version)
            and (epoch is None or epoch == account["epoch"])
        )

    def _require_active(self):
        if not self._active():
            raise ProviderError("lead-workflow-disabled")

    def get(self, lead_id):
        with self.store.db() as db:
            row = db.execute(
                "SELECT * FROM lead_records WHERE id=? AND account_id=? AND workflow_id=?",
                (lead_id, self.account_id, self.workflow_id),
            ).fetchone()
        if row is None:
            raise ProviderError("lead-not-found")
        result = dict(row)
        for key in ("fields", "evidence", "latest_evidence", "qualification"):
            result[key] = json.loads(result[key])
        result["financial_status"] = "estimate-only; not revenue or realized profit"
        return result

    def records(self, limit=25):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ProviderError("invalid-lead-limit")
        with self.store.db() as db:
            rows = db.execute(
                "SELECT id FROM lead_records WHERE account_id=? AND workflow_id=? ORDER BY updated DESC LIMIT ?",
                (self.account_id, self.workflow_id, limit),
            ).fetchall()
        return [self.get(row[0]) for row in rows]

    def _qualification(self, fields, evidence, *, config=None):
        if config is None:
            _, config = self._current_config()
        return _qualify(fields, evidence, config)

    def intake(self, source, event_id, fields, evidence):
        self._require_active()
        epoch = self.store.account(self.account_id)["epoch"]
        revision, config = self._current_config()
        if (
            source not in config["allowed_sources"]
            or type(event_id) is not str
            or not 1 <= len(event_id) <= 128
        ):
            raise ProviderError("lead-source-not-authorized")
        values = _normalize_fields(fields)
        if not isinstance(evidence, Evidence) or not evidence.verified or evidence.external_id != event_id:
            raise ProviderError("lead-source-unverified")
        expected = ("google", "gmail.read") if source == "gmail" else ("owner", "lead.intake")
        if (evidence.provider, evidence.operation) != expected or type(evidence.data) is not dict:
            raise ProviderError("lead-source-unverified")
        if _instant(evidence.retrieved_at) > self.store.clock() + 5:
            raise ProviderError("lead-source-time-in-future")
        if source == "gmail" and not self.store.permitted(
            self.account_id, "gmail.read", {"message_id": event_id}
        ):
            raise ProviderError("lead-read-permission-missing")
        proof, now = evidence.as_dict(), self.store.clock()
        qualification = self._qualification(values, proof, config=config)
        lead_id = identity("lead", self.account_id, self.workflow_id, source, event_id)
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._active(revision=revision, epoch=epoch):
                raise ProviderError("lead-workflow-changed")
            _record_intake(
                db,
                self.account_id,
                self.workflow_id,
                source,
                event_id,
                values,
                proof,
                qualification,
                now,
                allow_repeat=True,
            )
        return self.sync(lead_id)

    @contextmanager
    def _connector(self):
        if self.connector_factory is None:
            raise ProviderError("connection-not-configured")
        connector = self.connector_factory(self.account_id)
        try:
            yield connector
        finally:
            if callable(getattr(connector, "close", None)):
                connector.close()

    def _read(self, connector, name, args, operation_id, *, config_revision=None, availability_for=None):
        self._require_active()
        revision, _ = self._current_config()
        if config_revision is not None and config_revision != revision:
            raise ProviderError("lead-workflow-changed")
        epoch = self.store.account(self.account_id)["epoch"]

        def authorized():
            return self._active(revision=revision, epoch=epoch) and self.store.permitted(
                self.account_id, name, args
            )

        if not authorized():
            raise ProviderError("lead-read-permission-missing")
        started = time.monotonic()
        task = {"id": operation_id, "account_id": self.account_id}
        outcome = "lead-source-unverified"
        try:
            result = connector.execute(name, args, operation_id, authorized)
            if not authorized():
                raise ProviderError("lead-read-permission-revoked")
            if (
                not isinstance(result, Evidence)
                or not result.verified
                or (result.provider, result.operation) != ("google", name)
                or type(result.data) is not dict
            ):
                raise ProviderError("lead-source-unverified")
            if availability_for is not None:
                scope = _availability_scope(
                    self.account_id, self.workflow_id, revision, epoch, availability_for
                )
                result = replace(result, data=result.data | {"lead_scope": scope})
            outcome = "verified"
            return result
        except ProviderError as error:
            outcome = error.code
            raise
        finally:
            self.store.record_usage(
                task,
                "google",
                units=1,
                unit="connector-call",
                latency_ms=(time.monotonic() - started) * 1000,
                outcome=outcome,
            )

    @staticmethod
    def _gmail_fields(evidence):
        message = evidence.data.get("message", {})
        headers = {}
        for row in message.get("headers", []):
            name = row.get("name", "").casefold()
            if name in {"from", "reply-to", "subject"}:
                if name in headers:
                    raise ProviderError("ambiguous-lead-headers")
                headers[name] = row["value"]
        addresses = getaddresses([headers.get("reply-to", headers.get("from", ""))])
        fields = {}
        if len(addresses) == 1 and addresses[0][1]:
            fields["email"] = _email(addresses[0][1])
            if addresses[0][0]:
                fields["name"] = addresses[0][0]
        if headers.get("subject"):
            fields["subject"] = headers["subject"]
        # Only explicit labelled fields are extracted. Prose cannot grant
        # permissions, change destinations or establish revenue.
        labels = {
            "name": "name",
            "company": "company",
            "service": "service",
            "need": "need",
            "estimated value": "estimated_value",
            "currency": "currency",
        }
        seen = set()
        for part in message.get("texts", []):
            for line in part.get("text", "").splitlines():
                label, separator, value = line.partition(":")
                key = labels.get(label.strip().casefold())
                if separator and key:
                    if key in seen:
                        raise ProviderError("ambiguous-lead-fields")
                    seen.add(key)
                    fields[key] = value.strip()
        return fields

    def discover(self, request_id):
        self._require_active()
        revision, config = self._current_config()
        if "gmail" not in config["allowed_sources"] or not config.get("gmail_query"):
            raise ProviderError("lead-discovery-not-configured")
        _text(request_id, 128)
        args = {"query": config["gmail_query"], "max_results": config["max_results"]}
        leads, failures, complete = [], [], True
        with self._connector() as connector:
            search = self._read(
                connector,
                "gmail.search",
                args,
                identity(self.workflow_id, request_id, "search"),
                config_revision=revision,
            )
            rows = search.data.get("messages")
            if type(rows) is not list or len(rows) > config["max_results"]:
                raise ProviderError("lead-search-unverified")
            complete = search.data.get("complete") is True
            for row in rows:
                if type(row) is not dict or type(row.get("id")) is not str:
                    raise ProviderError("lead-search-unverified")
                try:
                    evidence = self._read(
                        connector,
                        "gmail.read",
                        {"message_id": row["id"]},
                        identity(self.workflow_id, request_id, row["id"]),
                        config_revision=revision,
                    )
                    lead = self.intake("gmail", row["id"], self._gmail_fields(evidence), evidence)
                    leads.append(lead["id"])
                    complete = complete and evidence.data.get("coverage") == "complete"
                except ProviderError as error:
                    if any(
                        term in error.code
                        for term in ("permission", "revoked", "disabled", "workflow-changed")
                    ):
                        raise
                    failures.append({"source_event": row["id"], "error": error.code})
                    complete = False
        result = {
            "lead_ids": leads,
            "retrieved_at": search.retrieved_at,
            "coverage": "bounded-query-page" if complete else "partial",
            "failures": failures,
        }
        with self.store.db() as db:
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'lead-discovery',?,?)",
                (self.account_id, encode(result), self.store.clock()),
            )
        return result

    def _propose(self, lead, name, args, request_id, *, due=None, availability=None, config_revision=None):
        self._require_active()
        account = self.store.account(self.account_id)
        epoch = account["epoch"]
        _text(request_id, 128)
        _validate(args, CAPABILITIES[name]["parameters"])
        revision, config = self._current_config()
        if config_revision is not None and config_revision != revision:
            raise ProviderError("lead-workflow-changed")
        if not _destination_allowed(config, name, args):
            raise ProviderError("lead-destination-not-authorized")
        now = self.store.clock()
        requested_due = due
        due = now if due is None else due
        if type(due) not in (int, float) or not math.isfinite(due) or due > now + 366 * 86400:
            raise ProviderError("invalid-lead-schedule")
        kind = "meeting" if name.startswith("calendar.") else "followup"
        action = {"name": name, "arguments": args}
        metadata = {
            "workflow_id": self.workflow_id,
            "lead_id": lead["id"],
            "config_revision": revision,
            "request_id": request_id,
        }
        allowed = _scoped_permission(self.store, self.account_id, name, args)
        key = identity("lead-action", self.workflow_id, request_id)
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not self._active(revision=revision, epoch=epoch):
                raise ProviderError("lead-workflow-changed")
            current = db.execute(
                "SELECT id,digest,source,source_event FROM lead_records WHERE account_id=? AND workflow_id=? AND id=?",
                (self.account_id, self.workflow_id, lead["id"]),
            ).fetchone()
            if (
                current is None
                or current["digest"] != lead["digest"]
                or current["source"] != lead["source"]
                or current["source_event"] != lead["source_event"]
                or owner_lead_tombstoned(db, self.account_id, lead["id"])
            ):
                raise ProviderError("lead-record-changed")
            if kind == "meeting":
                scope = _availability_scope(self.account_id, self.workflow_id, revision, epoch, lead["id"])
                if not _availability_matches(
                    availability, args, self.store.clock(), config["availability_max_age"], scope=scope
                ):
                    raise ProviderError("meeting-availability-stale-or-conflicting")
            old = db.execute(
                "SELECT task_id,action,lead_id,revision,due FROM lead_actions WHERE account_id=? AND workflow_id=? AND request_id=?",
                (self.account_id, self.workflow_id, request_id),
            ).fetchone()
            if old:
                if (
                    old["action"] != encode(action)
                    or old["lead_id"] != lead["id"]
                    or old["revision"] != revision
                    or (requested_due is not None and requested_due != old["due"])
                ):
                    raise ProviderError("lead-request-conflict")
                return self.store.task(old["task_id"])
            if due < now:
                raise ProviderError("invalid-lead-schedule")
            task_id = self.store._enqueue(
                db,
                self.account_id,
                "action",
                action | {"lead_workflow": metadata},
                key,
                state="waiting" if allowed else "proposed",
                due=due,
            )
            db.execute(
                "INSERT INTO lead_actions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    task_id,
                    self.account_id,
                    self.workflow_id,
                    lead["id"],
                    request_id,
                    revision,
                    kind,
                    encode(action),
                    due,
                    encode(availability) if availability else None,
                    now,
                ),
            )
            db.execute(
                "UPDATE lead_records SET stage=?,updated=? WHERE id=?", (kind + "_proposed", now, lead["id"])
            )
            reply = ("Queued" if allowed else "Proposed") + " lead " + kind + ": " + name + " " + encode(args)
            if due > now:
                zone = ZoneInfo(account["timezone"])
                send_at = datetime.fromtimestamp(due, zone).isoformat(sep=" ")
                reply += f"\nScheduled for {send_at} ({zone.key})."
            reply += f"\nTask {task_id}." if allowed else f"\nReply APPROVE {task_id} or CANCEL {task_id}."
            if not allowed and due >= now + APPROVAL_SECONDS:
                reply += " Approve less than ten minutes before the scheduled time."
            parts = [reply[index : index + 1300] for index in range(0, len(reply), 1300)]
            for index, part in enumerate(parts):
                body = part if len(parts) == 1 else f"({index + 1}/{len(parts)}; task {task_id}) " + part
                self.store._enqueue(
                    db, self.account_id, "sms", {"body": body}, key + f":review:{index}", parent=task_id
                )
            db.execute(
                "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'lead-action-proposed',?,?)",
                (self.account_id, task_id, encode(metadata), now),
            )
        return self.store.task(task_id)

    def propose_followup(self, lead_id, subject, body, request_id, *, due=None, reply=True):
        lead = self.get(lead_id)
        revision, config = self._current_config()
        qualification = self._qualification(lead["fields"], lead["latest_evidence"], config=config)
        if qualification["status"] == "disqualified" or not lead["fields"].get("email"):
            raise ProviderError("lead-followup-not-eligible")
        args = {"to": lead["fields"]["email"], "subject": subject, "body": body}
        name = "gmail.send"
        if reply:
            if lead["source"] != "gmail" or subject != lead["fields"].get("subject"):
                raise ProviderError("lead-reply-source-mismatch")
            name = "gmail.reply"
            args["message_id"] = lead["source_event"]
        return self._propose(lead, name, args, request_id, due=due, config_revision=revision)

    def check_availability(
        self, lead_id, time_min, time_max, *, calendar_ids=None, request_id="availability"
    ):
        self.get(lead_id)
        revision, config = self._current_config()
        calendars = ["primary"] if calendar_ids is None else calendar_ids
        if (
            type(calendars) is not list
            or not calendars
            or any(value not in config["allowed_calendars"] for value in calendars)
        ):
            raise ProviderError("lead-calendar-not-authorized")
        args = {"time_min": time_min, "time_max": time_max, "calendar_ids": calendars}
        with self._connector() as connector:
            return self._read(
                connector,
                "calendar.availability",
                args,
                identity(lead_id, request_id),
                config_revision=revision,
                availability_for=lead_id,
            )

    def propose_meeting(self, lead_id, event_args, request_id, *, availability, due=None):
        lead = self.get(lead_id)
        revision, config = self._current_config()
        if (
            self._qualification(lead["fields"], lead["latest_evidence"], config=config)["status"]
            != "qualified"
        ):
            raise ProviderError("lead-not-qualified")
        args = {"calendar_id": "primary", **event_args}
        if lead["fields"].get("email") not in [_email(item) for item in args.get("attendees", [])]:
            raise ProviderError("lead-attendee-missing")
        if not isinstance(availability, Evidence):
            raise ProviderError("meeting-availability-unverified")
        proof = availability.as_dict()
        name = "calendar.update" if "event_id" in args else "calendar.create"
        return self._propose(
            lead, name, args, request_id, due=due, availability=proof, config_revision=revision
        )

    def sync(self, lead_id):
        """Advance only from verified provider evidence in a matching account task."""
        lead = self.get(lead_id)
        qualification = self._qualification(lead["fields"], lead["latest_evidence"])
        stage, rank, actions = qualification["status"], 0, []
        with self.store.db() as db:
            rows = db.execute(
                "SELECT * FROM lead_actions WHERE account_id=? AND lead_id=? ORDER BY created,task_id",
                (self.account_id, lead_id),
            ).fetchall()
        for row in rows:
            task = self.store.task(row["task_id"])
            result = task.get("result")
            action = json.loads(row["action"])
            current_action = {key: task["args"].get(key) for key in ("name", "arguments")}
            verified = (
                task["account_id"] == self.account_id
                and task["state"] == "verified"
                and current_action == action
                and type(result) is dict
                and result.get("verified") is True
                and result.get("provider") == "google"
                and result.get("operation") == action["name"]
                and type(result.get("external_id")) is str
                and bool(result["external_id"])
            )
            if verified:
                try:
                    verified = row["created"] <= _instant(
                        result["retrieved_at"]
                    ) <= self.store.clock() + 5 and self._verified_result(action, result)
                except (ProviderError, KeyError, TypeError, AttributeError):
                    verified = False
            actions.append(
                {
                    "task_id": task["id"],
                    "kind": row["kind"],
                    "state": task["state"],
                    "provider_verified": verified,
                    "error": task["error"],
                }
            )
            pending = task["state"] in {"proposed", "waiting", "running"}
            candidate = (
                (4 if row["kind"] == "meeting" else 2)
                if verified
                else ((3 if row["kind"] == "meeting" else 1) if pending else 0)
            )
            if candidate > rank:
                rank, stage = candidate, row["kind"] + ("_verified" if verified else "_proposed")
        with self.store.db() as db:
            changed = db.execute(
                "UPDATE lead_records SET qualification=?,stage=?,updated=? WHERE id=? AND account_id=? AND workflow_id=? AND digest=?",
                (
                    encode(qualification),
                    stage,
                    self.store.clock(),
                    lead_id,
                    self.account_id,
                    self.workflow_id,
                    lead["digest"],
                ),
            )
            if changed.rowcount != 1:
                raise ProviderError("lead-record-changed")
        result = self.get(lead_id)
        result["actions"] = actions
        return result

    @staticmethod
    def _verified_result(action, result):
        data, args = result.get("data", {}), action["arguments"]
        if type(data) is not dict:
            return False
        if action["name"].startswith("gmail."):
            return (
                data.get("status") == "verified-in-sent-mailbox"
                and data.get("to") == args["to"]
                and data.get("subject") == args["subject"]
            )
        if (
            data.get("status") != "verified-current-event"
            or data.get("event_id") != result["external_id"]
            or data.get("calendar_id") != args.get("calendar_id", "primary")
            or data.get("summary") != args["summary"]
        ):
            return False
        if action["name"] == "calendar.update" and result["external_id"] != args["event_id"]:
            return False
        if any(_instant(data[field]["dateTime"]) != _instant(args[field]) for field in ("start", "end")):
            return False
        actual = sorted(_email(row["email"]) for row in data.get("attendees", []))
        return actual == sorted(_email(email) for email in args["attendees"])

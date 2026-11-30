"""Local owner management and independently supervised service entry points."""

import argparse
from contextlib import nullcontext
from datetime import datetime
import json
from pathlib import Path
import sys

from .config import build, diagnostics, read_config, secret, twilio_client
from .service import Application, WebhookIngress
from .store import Store


VOICE_PERMISSIONS = {"voice.inbound", "voice.outbound", "voice.audit"}


def _json_file(path):
    """Owner-only local input; bound the file and reject non-object documents."""
    with Path(path).open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("management-input-too-large")
    value = json.loads(raw.decode("utf-8-sig"))
    if type(value) is not dict:
        raise ValueError("management-object-required")
    return value


def _reconcile_google_action(pilot, store, account_id, task_id):
    from .contracts import ProviderError
    from .google import recover_google_connection
    from .privacy import blocked
    from .revisions import receipt_matches

    task = store.task(task_id)
    account = store.account(account_id)
    unresolved = task["state"] == "uncertain" or task["state"] == "failed" and task["stage"] == "issuing"
    if task["account_id"] != account_id or task["kind"] != "action" or not unresolved:
        raise ValueError("uncertain-connected-action-required")
    tokens = pilot.local_token_store
    if not account["enabled"] or pilot.connector is None or tokens is None:
        raise ValueError("current-account-connection-required")
    if store.google_connection_change(account_id) is not None and not recover_google_connection(
        store, tokens, account_id
    ):
        raise ProviderError("google-connection-changing", uncertain=True)
    connection = tokens.status(account_id)
    if not connection.get("connected"):
        raise ProviderError("reconciliation-google-connection-unavailable", uncertain=True)
    subject = connection["subject"]

    def current(db=None):
        with store.db() if db is None else nullcontext(db) as journal:
            row = journal.execute(
                "SELECT a.enabled,a.epoch,t.state,t.stage,t.args FROM tasks t JOIN accounts a ON a.id=t.account_id "
                "WHERE t.id=? AND t.account_id=? AND t.kind='action'",
                (task_id, account_id),
            ).fetchone()
            if (
                row is None
                or not row["enabled"]
                or row["epoch"] != account["epoch"]
                or row["state"] != task["state"]
                or row["stage"] != task["stage"]
                or json.loads(row["args"]) != task["args"]
            ):
                return False
        live = tokens.status(account_id)
        return live.get("connected") and live.get("subject") == subject

    # The connector binds its original reservation to the payload and Google subject.
    with pilot.connected(account_id) as connector:
        expected = task["args"].get("calendar_reschedule_source")
        evidence = connector.reconcile(
            task["args"]["name"],
            task["args"]["arguments"],
            task_id,
            current,
            **({"expected_reschedule_source": expected} if expected is not None else {}),
        )
    if not receipt_matches(task, evidence):
        raise ProviderError("reconciliation-result-unverified", uncertain=True)
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not current(db):
            raise ProviderError("reconciliation-permission-revoked", uncertain=True)
        db.execute(
            "UPDATE tasks SET state='verified',result=?,error=NULL WHERE id=? AND account_id=?",
            (json.dumps(evidence.as_dict()), task_id, account_id),
        )
        historical = task["epoch"] != account["epoch"] or blocked(db, account_id, task_id)
        db.execute(
            "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
            (
                account_id,
                task_id,
                "reconciled" if historical else "verified",
                json.dumps({"reconciled": True}),
                store.clock(),
            ),
        )
    return evidence.as_dict()


def _lead_command(args, config, store):
    from .contracts import Evidence
    from .leads import LeadWorkflow
    from .store import utc

    if args.command == "lead-configure":
        workflow = LeadWorkflow(store, args.account, _json_file(args.file), None)
        return {"workflow_id": workflow.workflow_id, "configuration": "saved", "external_action": False}
    connector = None
    if args.command in {"lead-discover", "lead-availability", "lead-meeting"}:
        connector = build(config, with_reasoning=False).connector
    workflow = LeadWorkflow.load(store, args.account, args.workflow, connector)
    if args.command == "lead-list":
        return [workflow.sync(lead["id"]) for lead in workflow.records()]
    if args.command == "lead-intake":
        return workflow.intake(
            "owner",
            args.event_id,
            _json_file(args.file),
            Evidence(
                "owner", "lead.intake", args.event_id, utc(store.clock()), {"source": "local-owner-input"}
            ),
        )
    if args.command == "lead-discover":
        return workflow.discover(args.request_id)
    if args.command == "lead-followup":
        content = _json_file(args.file)
        if set(content) != {"subject", "body"}:
            raise ValueError("followup-subject-and-body-required")
        due = None
        if args.due:
            at = datetime.fromisoformat(args.due.replace("Z", "+00:00"))
            if at.tzinfo is None or at.utcoffset() is None:
                raise ValueError("schedule-offset-required")
            due = at.timestamp()
        return workflow.propose_followup(
            args.lead,
            content["subject"],
            content["body"],
            args.request_id,
            due=due,
            reply=not args.new_message,
        )
    if args.command == "lead-availability":
        return workflow.check_availability(
            args.lead,
            args.start,
            args.end,
            calendar_ids=args.calendars,
            request_id=args.request_id,
        ).as_dict()
    if args.command == "lead-meeting":
        event = _json_file(args.file)
        evidence = workflow.check_availability(
            args.lead,
            event["start"],
            event["end"],
            calendar_ids=[event.get("calendar_id", "primary")],
            request_id=args.request_id + ":availability",
        )
        return workflow.propose_meeting(args.lead, event, args.request_id, availability=evidence)
    if args.command == "lead-sync":
        return workflow.sync(args.lead)
    raise ValueError("unknown-lead-operation")


def _bandwidth_sms_journal(db, account_id, task_id, row):
    from .bandwidth import (
        delivery_error_code,
        request_correlations,
        submission_error_type,
        valid_message_id,
        valid_retry_deadline,
    )
    from .provider_time import parse_provider_time
    from .store import pending_bandwidth_receipt_ids, utc

    scoped = (
        "SELECT id,detail,created FROM activity WHERE account_id=:account AND task_id=:task "
        "AND event='provider-boundary' AND json_valid(detail) "
        "AND json_extract(detail,'$.provider')='bandwidth' "
    )
    scoped_attempt = (
        "AND (json_extract(detail,'$.attempt')=:attempt OR "
        "(:attempt=1 AND json_type(detail,'$.attempt') IS NULL)) "
    )
    keys = {"account": account_id, "task": task_id, "attempt": row["attempts"]}
    rate_limit_conflict = row["state"] == "uncertain" and row["error"] in {
        "bandwidth-conflicting-handoff",
        "bandwidth-conflicting-delivery",
    }
    submission_attempt = row["attempts"]
    if rate_limit_conflict:
        conflict = db.execute(
            "SELECT json_extract(detail,'$.submission_attempt') FROM activity "
            "WHERE account_id=:account AND task_id=:task AND event='uncertain' "
            "AND json_extract(detail,'$.error')=:error ORDER BY id DESC LIMIT 1",
            keys | {"error": row["error"]},
        ).fetchone()
        if conflict and type(conflict[0]) is int and 1 <= conflict[0] <= row["attempts"]:
            submission_attempt = conflict[0]
    http = db.execute(
        scoped + scoped_attempt + "AND json_extract(detail,'$.phase')='http-response' LIMIT 2",
        keys | {"attempt": submission_attempt},
    ).fetchall()
    submission = None
    if len(http) == 1:
        detail = json.loads(http[0]["detail"])
        status = detail.get("status")
        if type(status) is int and 100 <= status <= 599:
            submission = {
                "http_status": status,
                "correlations": request_correlations(detail.get("correlations")),
                "recorded_at": utc(http[0]["created"]),
            }
            retry_at = detail.get("retry_not_before")
            if status == 429 and valid_retry_deadline(retry_at, http[0]["created"]):
                submission["retry_not_before"] = utc(retry_at)
            if 400 <= status < 500:
                types = db.execute(
                    scoped
                    + scoped_attempt
                    + "AND id>:response AND json_extract(detail,'$.phase')='submission-error-type' "
                    "AND json_extract(detail,'$.status')=:status LIMIT 2",
                    keys | {"attempt": submission_attempt, "response": http[0]["id"], "status": status},
                ).fetchall()
                if len(types) == 1:
                    reason = submission_error_type(status, json.loads(types[0]["detail"]).get("error_type"))
                    if reason is not None:
                        submission["provider_error_type"] = reason
    message_id = row["message_id"] if valid_message_id(row["message_id"]) else None
    conflicting_ids = (
        message_id is None
        and len(pending_bandwidth_receipt_ids(db, account_id, task_id, submission_attempt)) > 1
    )
    terminal = db.execute(
        scoped
        + "AND json_extract(detail,'$.phase') IN ('terminal-held','terminal-applied','terminal-conflict') "
        "AND json_extract(detail,'$.attempt')=:attempt "
        "AND (json_extract(detail,'$.phase')!='terminal-held' OR "
        "(:message IS NULL AND NOT :conflicting) OR json_extract(detail,'$.external_id')=:message) "
        "ORDER BY id DESC LIMIT 1",
        keys | {"attempt": submission_attempt, "message": message_id, "conflicting": conflicting_ids},
    ).fetchone()
    callback = None
    terminal_detail = None
    if terminal is not None:
        terminal_detail = json.loads(terminal["detail"])
        delivery = terminal_detail.get("delivery")
        if delivery in ("delivered", "undelivered", "uncertain"):
            stage = terminal_detail["phase"].removeprefix("terminal-")
            callback = {
                "stage": stage,
                "delivery": delivery,
                "recorded_at": utc(terminal["created"]),
            }
            code = terminal_detail.get("bandwidth_error_code")
            if (
                "bandwidth_error_code" not in terminal_detail
                and stage == "applied"
                and row["state"] == delivery
                and valid_message_id(message_id)
            ):
                # Older applied rows left the reason on the exact task result.
                code = row["bandwidth_error_code"]
            reason = delivery_error_code(code, delivery)
            if reason is not None:
                callback["provider_error_code"] = reason
    report = {
        "evidence": "local-sms-journal",
        "local_state": row["state"],
        "attempt": row["attempts"],
        "submission": submission,
        "provider_message_id": message_id,
        "callback": callback,
        "handset_verified": False,
    }
    if conflicting_ids:
        report["conflicting_callback_ids"] = True
    if rate_limit_conflict:
        if submission is not None and submission_attempt != row["attempts"]:
            report["submission_attempt"] = submission_attempt
        if row["error"] == "bandwidth-conflicting-handoff":
            report["unconfirmed_transport_handoff"] = True
    if valid_message_id(message_id) and row["state"] in {
        "submitted",
        "uncertain",
        "delivered",
        "undelivered",
    }:
        handoff = db.execute(
            scoped + "AND json_extract(detail,'$.phase')='handoff-observed' "
            "AND json_extract(detail,'$.attempt')=:attempt AND json_extract(detail,'$.external_id')=:message "
            "ORDER BY id LIMIT 1",
            keys | {"message": message_id},
        ).fetchone()
        if handoff is not None:
            detail = json.loads(handoff["detail"])
            at = parse_provider_time(detail.get("provider_occurred_at"))
            report["transport_handoff"] = {"recorded_at": utc(handoff["created"])}
            if at is not None and 0 <= at <= handoff["created"] + 30:
                report["transport_handoff"]["provider_occurred_at"] = utc(at)
    if (
        message_id is None
        and not conflicting_ids
        and row["stage"] == "issuing"
        and row["state"] in {"running", "uncertain"}
        and row["attempts"] > 0
        and submission is not None
        and submission["http_status"] == 202
    ):
        candidates = db.execute(
            scoped + scoped_attempt + "AND json_extract(detail,'$.phase')='response-object' LIMIT 2",
            keys,
        ).fetchall()
        if len(candidates) == 1:
            candidate = json.loads(candidates[0]["detail"])
            native_id = candidate.get("external_id")
            if (
                valid_message_id(native_id)
                and type(candidate.get("status")) is int
                and candidate["status"] == 202
                and type(candidate.get("segments")) is int
                and candidate["segments"] == 1
                and (terminal_detail is None or terminal_detail.get("external_id") == native_id)
            ):
                report["unvalidated_response_message_id"] = native_id
    return report


def _bandwidth_turn_journal(db, account_id, epoch, event_id):
    """Read one recorded Bandwidth turn and the notices belonging to it."""
    from .bandwidth import valid_message_id
    from .provider_time import parse_provider_time
    from .privacy import blocked
    from .store import identity, utc

    if not valid_message_id(event_id):
        raise ValueError("bandwidth-inbound-event-invalid")
    turn_id = identity(account_id, "conversation", event_id)
    scope = {"account": account_id, "epoch": epoch, "event": event_id, "turn": turn_id}
    source = db.execute(
        "SELECT r.created,t.state FROM receipts r JOIN tasks t ON t.account_id=r.account_id "
        "WHERE r.account_id=:account AND r.event_id=:event AND t.id=:turn AND t.epoch=:epoch "
        "AND t.kind='conversation' AND json_extract(t.args,'$.event_id')=r.event_id "
        "AND json_type(t.args,'$.messages_binding') IS NULL",
        scope,
    ).fetchone()
    if source is None:
        raise ValueError("bandwidth-inbound-turn-missing")

    actions = db.execute(
        "SELECT id,state,json_extract(args,'$.name') AS operation,"
        "CASE WHEN state='verified' AND json_extract(result,'$.provider')='google' "
        "AND json_extract(result,'$.operation')=json_extract(args,'$.name') "
        "AND json_type(result,'$.verified')='true' "
        "THEN json_extract(result,'$.retrieved_at') END AS google_observed_at FROM tasks "
        "WHERE account_id=:account AND epoch=:epoch AND kind='action' AND parent=:turn LIMIT 2",
        scope,
    ).fetchall()
    if len(actions) > 1:
        raise ValueError("bandwidth-inbound-action-ambiguous")
    action = actions[0] if actions else None
    parts = db.execute(
        "SELECT id,parent,state,stage,attempts,error,"
        "json_extract(result,'$.external_id') AS message_id,"
        "json_extract(result,'$.bandwidth_error_code') AS bandwidth_error_code "
        "FROM tasks WHERE account_id=:account AND epoch=:epoch AND kind='sms' "
        "AND (parent=:turn OR parent=:action) AND json_type(args,'$.messages_binding') IS NULL "
        "ORDER BY created,rowid LIMIT 257",
        scope | {"action": action["id"] if action else None},
    ).fetchall()
    if len(parts) > 256:
        raise ValueError("bandwidth-inbound-turn-too-many-parts")
    has_privacy_items = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='privacy_items'"
    ).fetchone()
    item_ids = [event_id, turn_id, *(row["id"] for row in actions + parts)]
    if has_privacy_items and any(blocked(db, account_id, item) for item in item_ids):
        raise ValueError("bandwidth-inbound-turn-missing")
    google_receipt = None
    if action is not None and parse_provider_time(action["google_observed_at"]) is not None:
        google_receipt = {"verified": True, "retrieved_at": action["google_observed_at"]}
    return {
        "evidence": "local-bandwidth-turn-journal",
        "inbound": {"receipt_id": event_id, "recorded_at": utc(source["created"]), "state": source["state"]},
        "action": (
            {"task_id": action["id"], "operation": action["operation"], "state": action["state"]}
            if action is not None
            else None
        ),
        "google_receipt": google_receipt,
        "outbound": [
            {"task_id": row["id"], "parent_task_id": row["parent"]}
            | _bandwidth_sms_journal(db, account_id, row["id"], row)
            for row in parts
        ],
        "handset_verified": False,
    }


def _bandwidth_check(args, config, database):
    from contextlib import closing
    import sqlite3

    from .bandwidth import BandwidthClient, sms_callback_path, valid_callback_origin, valid_message_id
    from .provider_time import parse_provider_time

    if (
        args.command == "bandwidth-sms-check"
        and args.journal_only
        and not (args.outbound_task or args.inbound_event)
    ):
        raise ValueError("bandwidth-journal-requires-outbound-task")

    probe = None
    if args.command == "bandwidth-sms-check" and args.probe_journal:
        probe = _json_file(args.probe_journal)
        if probe.get("stage") != "uncertain" or probe.get("delivery") != "unknown":
            raise ValueError("bandwidth-uncertain-probe-required")

    def origin_state(origin):
        if origin is None or origin == "":
            return "unconfigured"
        return "configured" if valid_callback_origin(origin) else "invalid"

    lookup_options = {}
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        route = db.execute(
            "SELECT number,owner,provider_account,epoch FROM accounts WHERE id=? AND sms_provider='bandwidth'",
            (args.account,),
        ).fetchone()
        provider = config.get("bandwidth", {}).get(args.account)
        if not route or not provider or provider.get("account_id") != route["provider_account"]:
            raise ValueError("provider-account-mismatch")
        if args.command == "bandwidth-sms-check" and args.inbound_event is not None:
            return _bandwidth_turn_journal(db, args.account, route["epoch"], args.inbound_event)
        if args.command == "bandwidth-sms-access-check" or (
            args.command == "bandwidth-sms-check" and args.verified_inbound
        ):
            verified_inbound = db.execute(
                "SELECT r.event_id FROM activity a JOIN receipts r ON r.account_id=a.account_id "
                "AND r.event_id=json_extract(a.detail,'$.receipt') WHERE a.account_id=? "
                "AND a.event='number-route-verified' AND json_extract(a.detail,'$.provider')='bandwidth' "
                "AND json_extract(a.detail,'$.method')='authenticated-owner-sms-challenge' "
                "ORDER BY a.id DESC LIMIT 1",
                (args.account,),
            ).fetchone()
        if args.command == "bandwidth-sms-check":
            if args.verified_inbound:
                if verified_inbound is None:
                    raise ValueError("bandwidth-verified-inbound-missing")
                message_id, sender, recipient, direction = (
                    verified_inbound[0],
                    route["owner"],
                    route["number"],
                    "INBOUND",
                )
            elif probe is None:
                from .privacy import blocked

                # The disabled pilot may be several schema versions behind. This
                # command must not migrate a journal just to inspect a saved send.
                has_privacy_items = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='privacy_items'"
                ).fetchone()
                row = db.execute(
                    "SELECT json_extract(t.result,'$.external_id') AS message_id,t.state,t.stage,t.attempts,t.error,"
                    "json_extract(t.result,'$.bandwidth_error_code') AS bandwidth_error_code "
                    "FROM tasks t "
                    "WHERE t.id=? AND t.account_id=? AND t.epoch=? AND t.kind='sms' "
                    "AND json_type(t.args,'$.messages_binding') IS NULL",
                    (args.outbound_task, args.account, route["epoch"]),
                ).fetchone()
                if row is None or (has_privacy_items and blocked(db, args.account, args.outbound_task)):
                    raise ValueError("bandwidth-outbound-task-missing")
                local = {"local_state": row["state"]}
                message_id = row["message_id"] if valid_message_id(row["message_id"]) else None
                if args.journal_only or message_id is None:
                    journal = _bandwidth_sms_journal(db, args.account, args.outbound_task, row)
                    if args.journal_only:
                        return journal
                    message_id = journal.get("unvalidated_response_message_id")
                    if message_id is not None:
                        observed = parse_provider_time(journal["submission"]["recorded_at"])
                        if observed is None:
                            raise ValueError("bandwidth-candidate-time-invalid")
                        lookup_options["response_observed_at"] = observed
                        local |= {"acceptance_verified": False, "lookup_source": "unvalidated-202-response"}
                if message_id is None:
                    response = db.execute(
                        "SELECT MIN(json_extract(detail,'$.status')) FROM activity "
                        "WHERE account_id=:account AND task_id=:task "
                        "AND event='provider-boundary' AND json_extract(detail,'$.provider')='bandwidth' "
                        "AND json_extract(detail,'$.phase')='http-response' "
                        "AND (json_extract(detail,'$.attempt')=:attempt OR "
                        "(:attempt=1 AND json_type(detail,'$.attempt') IS NULL)) "
                        "HAVING COUNT(DISTINCT json_extract(detail,'$.status'))=1",
                        {"account": args.account, "task": args.outbound_task, "attempt": row["attempts"]},
                    ).fetchone()
                    if response and type(response[0]) is int and 100 <= response[0] <= 599:
                        local["submission_http_status"] = response[0]
                    return local | {"evidence": "no-saved-message-id", "handset_verified": False}
                sender, recipient, direction = route["number"], route["owner"], "OUTBOUND"
    client = BandwidthClient(
        route["provider_account"], secret(provider, "client_id_env"), secret(provider, "client_secret_env")
    )
    try:
        if args.command == "bandwidth-voice-check":
            from .bandwidth_voice import BANDWIDTH_VOICE_PREFIX

            options = config.get("voice", {}).get("accounts", {}).get(args.account, {})
            configured = options.get("provider") == "bandwidth"
            base = options.get("public_base_url", config.get("public_base_url")) if configured else None
            if isinstance(base, str) and base.endswith("/") and valid_callback_origin(base[:-1]):
                base = base[:-1]
            origin = origin_state(base)
            expected = options.get("application_id") if configured else None
            callbacks = None
            if expected and origin == "configured":
                prefix = base + BANDWIDTH_VOICE_PREFIX
                callbacks = prefix + "initiate", prefix + "disconnect"
            arguments = (
                {"expected_application": expected, "expected_callbacks": callbacks} if expected else {}
            )
            return client.inspect_voice(route["number"], **arguments) | {
                "local_route": {
                    "bandwidth_voice_configured": configured,
                    "voice_enabled": configured and options.get("enabled") is True,
                    "public_origin": origin,
                }
            }
        if args.command == "bandwidth-sms-access-check":
            base = config.get("public_base_url")
            origin = origin_state(base)
            allowance = config.get("limits", {}).get("sms_per_24h", 0)
            expected = base + sms_callback_path(args.account) if origin == "configured" else None
            return client.inspect_sms_access(
                provider.get("application_id"),
                number=route["number"],
                read_products=args.read_products,
                read_http_feature=args.read_http_feature,
                expected_callback=expected,
            ) | {
                "saved_verified_inbound": verified_inbound is not None,
                "local_route": {
                    "public_origin": origin,
                    "sms_limit_positive": type(allowance) is int and allowance > 0,
                },
            }
        if probe is not None:
            return client.inspect_probe_window(route["number"], route["owner"], probe.get("at")) | {
                "local_state": "uncertain"
            }
        report = client.inspect_message(
            message_id, sender, recipient, direction=direction, **lookup_options
        ) | {"direction": direction}
        return report if args.verified_inbound else report | local
    finally:
        client.close()


def parser():
    command = argparse.ArgumentParser(prog="vance")
    command.add_argument("--config", default="pilot.local.json")
    sub = command.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    register = sub.add_parser("account-add")
    register.add_argument("account")
    register.add_argument("--owner", required=True)
    register.add_argument("--number", required=True)
    register.add_argument("--provider-account", required=True)
    register.add_argument("--timezone", required=True)
    register.add_argument("--sms-provider", choices=("twilio", "bandwidth"), default="twilio")
    for name in ("link", "verify-number", "status", "google-connect", "google-revoke"):
        sub.add_parser(name).add_argument("account")
    sub.add_parser("bandwidth-voice-check", help="Read existing Bandwidth Voice provisioning").add_argument(
        "account"
    )
    sms_access = sub.add_parser("bandwidth-sms-access-check", help="Read Bandwidth SMS access evidence")
    sms_access.add_argument("account")
    sms_access.add_argument(
        "--read-products", action="store_true", help="Also read the account product catalog"
    )
    sms_access.add_argument(
        "--read-http-feature", action="store_true", help="Also read account-level HTTP Messaging settings"
    )
    rcs_check = sub.add_parser("rcs-readiness", help="Inspect the owner's configured RCS test route")
    rcs_check.add_argument("account")
    rcs_check.add_argument(
        "--check-provider", action="store_true", help="Read the configured tester, launch and capabilities"
    )
    hume_check = sub.add_parser("hume-readiness", help="Check Hume product access without sending audio")
    hume_check.add_argument("--check-provider", action="store_true", help="Read Hume run-list access")
    imessage_check = sub.add_parser("imessage-readiness", help="Read metadata for one selected Messages chat")
    imessage_check.add_argument("--database", required=True, type=Path, help="Explicit Messages SQLite path")
    imessage_check.add_argument("--binding-file", required=True, help="Private JSON route and optional GUID")
    bandwidth_sms = sub.add_parser("bandwidth-sms-check", help="Read provider metadata for one saved SMS")
    bandwidth_sms.add_argument("account")
    message = bandwidth_sms.add_mutually_exclusive_group(required=True)
    message.add_argument(
        "--verified-inbound", action="store_true", help="Use the saved number challenge receipt"
    )
    message.add_argument("--outbound-task", help="Use a saved outbound SMS task ID")
    message.add_argument("--inbound-event", help="Read one recorded inbound turn and its related SMS journal")
    message.add_argument("--probe-journal", type=Path, help="Inspect the window of a private legacy probe")
    bandwidth_sms.add_argument(
        "--journal-only",
        action="store_true",
        help="Read local journal evidence without provider access",
    )
    preferences = sub.add_parser("preferences")
    preferences.add_argument("account")
    preferences.add_argument("--set", dest="update", help="JSON object of owner preferences")
    sub.add_parser("contacts", help="Inspect locally confirmed mail contacts").add_argument("account")
    contact_set = sub.add_parser("contact-set", help="Confirm or update one local mail contact")
    contact_set.add_argument("account")
    contact_set.add_argument("alias")
    contact_set.add_argument("address")
    contact_set.add_argument("--hours", type=float, help="Optional confirmation expiry")
    contact_remove = sub.add_parser("contact-remove", help="Remove one local mail contact")
    contact_remove.add_argument("account")
    contact_remove.add_argument("alias")
    company = sub.add_parser("company-inspect", help="Inspect private company facts and home drafts locally")
    company.add_argument("account")
    company.add_argument("context")
    company_settings = sub.add_parser(
        "company-settings", help="Inspect or change local company recall/check-ins"
    )
    company_settings.add_argument("account")
    company_settings.add_argument("context")
    company_settings.add_argument(
        "--command",
        dest="control_command",
        help="Exact Company recall/check-ins command; does not start a worker",
    )
    crew_mute = sub.add_parser(
        "company-priority-mute", help="Mute an active local crew profile from the operator console"
    )
    crew_mute.add_argument("account")
    crew_mute.add_argument("--arm", action="store_true", help="Prepare the control and mute on Enter")
    erase = sub.add_parser(
        "company-erase", help="Erase scoped local content; uncertain outcomes require reconciliation"
    )
    erase.add_argument("account")
    erase.add_argument("context")
    resume = sub.add_parser("company-erasure-resume", help="Resume a scoped erasure by its opaque job ID")
    resume.add_argument("account")
    resume.add_argument("job")
    grant = sub.add_parser("grant")
    grant.add_argument("account")
    grant.add_argument("capability")
    grant.add_argument("--constraints", default="{}", help="JSON of exact field values or allow-lists")
    grant.add_argument("--hours", type=float, default=24)
    revoke = sub.add_parser("revoke")
    revoke.add_argument("account")
    revoke.add_argument("capability")
    reconcile = sub.add_parser("reconcile")
    reconcile.add_argument("account")
    reconcile.add_argument("task")
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8787)
    serve.add_argument("--supervised", action="store_true", help=argparse.SUPPRESS)
    serve.add_argument("--runtime-instance", help=argparse.SUPPRESS)
    ingress = sub.add_parser("ingress", help="Run a channel-scoped loopback tunnel target")
    ingress.add_argument("--channel", choices=("sms", "rcs"), default="sms")
    ingress.add_argument("--port", type=int, default=8790)
    ingress.add_argument("--supervised", action="store_true", help=argparse.SUPPRESS)
    worker = sub.add_parser("worker")
    worker.add_argument("--once", action="store_true")
    worker.add_argument("--supervised", action="store_true", help=argparse.SUPPRESS)
    model = sub.add_parser("model-run", help="Run the explicitly configured local inference server")
    model.add_argument("--supervised", action="store_true", help=argparse.SUPPRESS)
    runtime = sub.add_parser("runtime-run", help="Run loopback web/worker supervision in the foreground")
    runtime.add_argument("--port", type=int, default=8787)
    sub.add_parser("runtime-status")
    runtime_stop = sub.add_parser("runtime-stop")
    runtime_stop.add_argument("--timeout", type=int, default=90)
    pin = sub.add_parser("voice-pin")
    pin.add_argument("account")
    pin.add_argument("--call-sid")
    pin.add_argument("--lifetime", type=int, default=300)
    for name in ("voice-dial", "voice-reconcile"):
        voice = sub.add_parser(name)
        voice.add_argument("account")
        voice.add_argument(
            "--operation-id", required=True, help="Stable 32-character lowercase hex operation ID"
        )
    lead_config = sub.add_parser("lead-configure")
    lead_config.add_argument("account")
    lead_config.add_argument("--file", required=True, help="Private JSON workflow configuration")
    for name in (
        "lead-list",
        "lead-intake",
        "lead-discover",
        "lead-followup",
        "lead-availability",
        "lead-meeting",
        "lead-sync",
    ):
        lead = sub.add_parser(name)
        lead.add_argument("account")
        lead.add_argument("--workflow", default="default")
        if name in {"lead-followup", "lead-availability", "lead-meeting", "lead-sync"}:
            lead.add_argument("lead")
        if name in {"lead-intake", "lead-followup", "lead-meeting"}:
            lead.add_argument("--file", required=True)
        if name == "lead-intake":
            lead.add_argument("--event-id", required=True)
        if name in {"lead-discover", "lead-followup", "lead-availability", "lead-meeting"}:
            lead.add_argument("--request-id", required=True)
        if name == "lead-followup":
            lead.add_argument(
                "--new-message", action="store_true", help="Use send instead of replying to a Gmail source"
            )
            lead.add_argument("--due", help="ISO8601 time including UTC offset")
        if name == "lead-availability":
            lead.add_argument("--start", required=True)
            lead.add_argument("--end", required=True)
            lead.add_argument("--calendars", nargs="+", default=["primary"])
    return command


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "hume-readiness":
            from .hume_readiness import inspect_access

            print(json.dumps(inspect_access(check_provider=args.check_provider), indent=2))
            return 0
        if args.command == "imessage-readiness":
            from .mac_messages import inspect_readiness

            print(json.dumps(inspect_readiness(args.database, _json_file(args.binding_file)), indent=2))
            return 0
        config = read_config(args.config)
        state = Path(config["state_directory"])
        database = state / "pilot.sqlite3"
        if args.command == "rcs-readiness":
            from .rbm_runtime import inspect_readiness

            print(
                json.dumps(
                    inspect_readiness(config, database, args.account, check_provider=args.check_provider),
                    indent=2,
                )
            )
            return 0
        if args.command in {"bandwidth-voice-check", "bandwidth-sms-check", "bandwidth-sms-access-check"}:
            print(json.dumps(_bandwidth_check(args, config, database), indent=2))
            return 0
        if args.command == "company-priority-mute" and not database.is_file():
            raise ValueError("crew-profile-not-initialized")
        store = Store(database)
        if args.command == "doctor":
            print(json.dumps(diagnostics(config), indent=2))
        elif args.command == "account-add":
            store.register(
                args.account,
                args.owner,
                args.number,
                args.provider_account,
                args.timezone,
                sms_provider=args.sms_provider,
            )
            print("Account registered; number provisioning and phone-possession verification still required.")
        elif args.command == "verify-number":
            account = store.account(args.account)
            if account.get("sms_provider", "twilio") == "bandwidth":
                provider = config.get("bandwidth", {}).get(args.account)
                if not provider or provider.get("account_id") != account["provider_account"]:
                    raise ValueError("provider-account-mismatch")
                challenge = store.begin_number_verification(args.account)
                print("Number-route and phone-possession verification are pending.")
                print(
                    "From your configured owner phone, send this exact text to your configured Vance number "
                    "within 10 minutes. Verification requires the authenticated provider callback:"
                )
                print(challenge)
                return 0
            provider = config["twilio"][args.account]
            if provider["account_sid"] != account["provider_account"]:
                raise ValueError("provider-account-mismatch")
            rows = twilio_client(provider).incoming_phone_numbers.list(
                phone_number=account["number"], limit=2
            )
            verified = (
                len(rows) == 1
                and rows[0].account_sid == provider["account_sid"]
                and rows[0].phone_number == account["number"]
                and rows[0].capabilities.get("sms") is True
            )
            store.set_provisioned(args.account, verified=verified)
            print(
                "Dedicated number ownership/SMS capability verified."
                if verified
                else "Number verification failed."
            )
            return 0 if verified else 2
        elif args.command == "link":
            account = store.account(args.account)
            if not account["provisioned"]:
                raise ValueError("verify-number-first")
            print(
                "From your configured owner phone, send this to your configured Vance number within 10 minutes:"
            )
            print(store.begin_link(args.account))
        elif args.command == "status":
            print(json.dumps(store.status(args.account), indent=2))
        elif args.command in {"contacts", "contact-set", "contact-remove"}:
            from . import contacts

            if args.command == "contact-set":
                contacts.save(store, args.account, args.alias, args.address, hours=args.hours)
                print("Contact confirmed.")
            elif args.command == "contact-remove":
                removed = contacts.remove(store, args.account, args.alias)
                print("Contact removed." if removed else "No matching local contact.")
            else:
                print(json.dumps(contacts.inspect(store, args.account), indent=2, ensure_ascii=True))
        elif args.command == "company-settings":
            from .company_controls import configure, settings

            value = (
                configure(store, args.account, args.context, args.control_command)
                if args.control_command
                else settings(store, args.account, args.context)
            )
            print(json.dumps(value, indent=2))
        elif args.command == "company-inspect":
            from .presence import inspect

            print(json.dumps(inspect(store, args.account, args.context), indent=2))
        elif args.command == "company-priority-mute":
            from .company_controls import settle_local_crew_mute, validate_local_crew
            from .crew_mute import publish_request, request_path

            validate_local_crew(store, args.account)
            if args.arm:
                print(json.dumps({"armed": True}), flush=True)
                if sys.stdin.readline(2) != "\n":
                    raise ValueError("crew-priority-enter-required")

            publish_request(request_path(database))
            _, receipt = settle_local_crew_mute(store, args.account)
            print(json.dumps(receipt))
        elif args.command in {"company-erase", "company-erasure-resume"}:
            from .privacy import erase_company

            pilot = build(config, with_reasoning=False)
            try:
                print(
                    json.dumps(
                        erase_company(
                            store,
                            args.account,
                            getattr(args, "context", None),
                            token_store=pilot.local_token_store,
                            resume_job=getattr(args, "job", None),
                        ),
                        indent=2,
                    )
                )
            finally:
                pilot.close()
        elif args.command == "preferences":
            if args.update:
                from .policy import contact_decision

                update = json.loads(args.update)
                prefs = store.account(args.account)["preferences"] | update
                decision = contact_decision(prefs, store.clock())
                if decision["reason"] == "invalid-policy":
                    raise ValueError("invalid-preferences")
                store.set_preferences(args.account, update)
            print(json.dumps(store.account(args.account)["preferences"], indent=2))
        elif args.command == "grant":
            capabilities = VOICE_PERMISSIONS | set(build(config, with_reasoning=False).capabilities)
            if args.capability not in capabilities or not 0 < args.hours <= 8760:
                raise ValueError("invalid-grant")
            store.grant(
                args.account, args.capability, json.loads(args.constraints), store.clock() + args.hours * 3600
            )
            print("Standing permission recorded for the specified capability and constraints.")
        elif args.command == "revoke":
            store.revoke(args.account, args.capability)
            print("Permission revoked; pending work must satisfy the new permission revision.")
        elif args.command == "reconcile":
            pilot = build(config, with_reasoning=False)
            try:
                print(json.dumps(_reconcile_google_action(pilot, store, args.account, args.task), indent=2))
            finally:
                pilot.close()
        elif args.command in ("google-connect", "google-revoke"):
            from .google import (
                EncryptedTokenStore,
                authorize_google,
                publish_google_connection,
                revoke_google,
            )

            store.account(args.account)
            token_store = EncryptedTokenStore(
                state / "google",
                secret(config["google"], "encryption_key_env"),
                on_revoke=lambda account_id, revision: store.revoke(
                    account_id, "google", provider_revision=revision
                ),
            )
            if args.command == "google-connect":
                authorize_google(
                    args.account,
                    config["google"]["client_secrets_file"],
                    token_store,
                    publish=lambda record, revision: publish_google_connection(
                        store, token_store, args.account, record, revision
                    ),
                )
                print("Google connection saved. Tool permissions remain separate.")
            else:
                print(json.dumps(revoke_google(args.account, token_store)))
        elif args.command.startswith("lead-"):
            print(json.dumps(_lead_command(args, config, store), indent=2))
        elif args.command.startswith("voice-"):
            from .voice_service import build_voice_services

            voices = build_voice_services(build(config, with_reasoning=False), config)
            try:
                if args.command == "voice-pin":
                    print("One-use voice PIN (keep private; no call has been placed):")
                    print(voices.issue_pin(args.account, call_sid=args.call_sid, lifetime=args.lifetime))
                elif args.command == "voice-dial":
                    print(json.dumps(voices.dial(args.account, args.operation_id).as_dict(), indent=2))
                else:
                    evidence = voices.reconcile(args.account, args.operation_id)
                    print(json.dumps(evidence.as_dict(), indent=2))
            finally:
                voices.close()
        elif args.command.startswith("runtime-"):
            from .supervision import runtime_directory, runtime_status, stop_runtime, supervise

            if args.command == "runtime-run":
                return supervise(args.config, port=args.port)
            if args.command == "runtime-stop":
                if not 1 <= args.timeout <= 90:
                    raise ValueError("runtime-stop-timeout-invalid")
                result = stop_runtime(runtime_directory(config), timeout=args.timeout)
            else:
                result = runtime_status(runtime_directory(config))
            print(json.dumps(result, indent=2))
            if result.get("stop_complete") is False:
                return 2
        elif args.command in {"serve", "worker", "model-run", "ingress"}:
            from .lifecycle import run_web, stop_event
            from .supervision import RuntimeLock, runtime_directory

            role = {"serve": "web", "worker": "worker", "model-run": "model", "ingress": "ingress"}[
                args.command
            ]
            ownership = RuntimeLock(runtime_directory(config) / (role + ".lock"))
            # A second supervisor must not overlap a child that is still draining
            # after its original supervisor crashed. Manual services share this guard.
            if not ownership.claim():
                raise ValueError("service-already-running")
            try:
                with stop_event(supervised=args.supervised) as stop:
                    if args.command == "model-run":
                        from .model_runtime import run_model

                        return run_model(config, stop)
                    rcs_ingress = args.command == "ingress" and args.channel == "rcs"
                    rbm_role = (
                        "ingress"
                        if rcs_ingress
                        else "worker"
                        if args.command == "worker"
                        else "web"
                        if args.command == "serve"
                        else None
                    )
                    pilot = build(config, with_reasoning=args.command != "ingress", rbm_role=rbm_role)
                    try:
                        if args.command == "ingress":
                            if not 1 <= args.port <= 65535:
                                raise ValueError("invalid-ingress-port")
                            ingress_app = Application(pilot, include_sms=not rcs_ingress)
                            if rcs_ingress and not ingress_app.routes:
                                raise ValueError("rbm-ingress-route-required")
                            drained = run_web(WebhookIngress(ingress_app), "127.0.0.1", args.port, stop)
                            if not drained:
                                return 2
                        elif args.command == "worker":
                            from .presence import recover_home_link

                            if not stop.is_set():
                                recover_home_link(pilot.store, token_store=pilot.local_token_store)
                                if args.once:
                                    pilot.run_once()
                                else:
                                    pilot.run_worker(stop)
                        else:
                            if args.host not in ("127.0.0.1", "::1", "localhost") and not config.get(
                                "allow_public_bind", False
                            ):
                                raise ValueError("public-bind-not-authorized-in-config")
                            from .voice_service import build_voice_services

                            voices = build_voice_services(pilot, config)
                            try:
                                with voices.mounted_bandwidth_ingress(
                                    config.get("voice", {}).get("bandwidth_ingress"), private_port=args.port
                                ) as ingress:
                                    drained = run_web(
                                        Application(
                                            pilot, voice=voices, runtime_instance=args.runtime_instance
                                        ),
                                        args.host,
                                        args.port,
                                        stop,
                                        ingress=ingress,
                                    )
                                if not drained:
                                    return 2
                            finally:
                                voices.close()
                    finally:
                        pilot.close()
            finally:
                ownership.close()
        return 0
    except (ValueError, KeyError, OSError) as exc:
        # Only configuration categories from our code are shown. Paths/provider errors may contain data.
        print(
            "Vance could not start this operation ("
            + type(exc).__name__
            + "). Check configuration with doctor.",
            file=sys.stderr,
        )
        return 2
    except Exception as exc:
        from .contracts import ProviderError

        if isinstance(exc, ProviderError):
            print(
                "Provider operation: " + exc.code + (" (outcome uncertain)" if exc.uncertain else ""),
                file=sys.stderr,
            )
            return 2
        print("Vance operation failed; no completion is claimed. Check local activity.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

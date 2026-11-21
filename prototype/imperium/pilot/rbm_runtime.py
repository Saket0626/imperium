"""Configured tester-only RBM runtime and its split-process authority cache."""

from contextlib import nullcontext
import hashlib
import json
import os
import re
import secrets
import sqlite3
from typing import Any
from uuid import uuid4

from google.auth.exceptions import GoogleAuthError
import requests

from . import privacy
from .contracts import ProviderError
from .provider_time import parse_provider_time
from .rbm import RbmChannel, RbmTesterGrant, _HOSTS, valid_rbm_address, valid_rbm_webhook_token
from .sqlite_reads import read_connection
from .store import encode, identity

_MANAGEMENT = "https://businesscommunications.googleapis.com/v1"
_TOKEN_URI = "https://oauth2.googleapis.com/token"
_SCOPE = "https://www.googleapis.com/auth/"
_REFRESH_SECONDS = 30
_VALID_SECONDS = 90
_BRAND = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_ENV = re.compile(r"VANCE_[A-Z0-9_]{1,96}\Z")
_LAUNCH_REGION = re.compile(r"(?:/v1/)?regions/([A-Za-z0-9_-]{1,128})\Z")
_LAUNCH_STATES = ("PENDING", "LAUNCHED", "REJECTED", "SUSPENDED", "UNLAUNCHED")
_REQUEST_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}\Z")


def _configured_secret(route, key):
    name = route.get(key)
    return os.environ.get(name) if type(name) is str and _ENV.fullmatch(name) else None


def _secret(route, key):
    value = _configured_secret(route, key)
    if not value:
        raise ValueError("rbm-secret-unavailable")
    return value


def _read_json(session, url, **kwargs):
    try:
        with session.get(url, timeout=(4, 6), allow_redirects=False, **kwargs) as response:
            status = response.status_code
            result = {"http_status": status}
            for name in ("x-goog-request-id", "x-request-id"):
                value = response.headers.get(name)
                if type(value) is str and _REQUEST_ID.fullmatch(value):
                    result["request_id"] = value
                    break
            if status != 200:
                return None, result | {"state": "http-error"}
            try:
                body = response.json()
            except (ValueError, RecursionError):
                body = None
            if type(body) is not dict:
                return None, result | {"state": "invalid-response"}
            return body, result | {"state": "read"}
    except GoogleAuthError:
        return None, {"state": "oauth-unavailable"}
    except (requests.RequestException, OSError, ValueError):
        return None, {"state": "request-unavailable"}


def _read_tester_authority(session, agent, owner, brand):
    """Share the exact tester and launch checks with the runtime."""
    agent_id = agent.removesuffix("@rbm.goog")
    tester_name = f"testers/{owner}"
    tester, report = _read_json(session, f"{_MANAGEMENT}/{tester_name}", params={"agentId": agent_id})
    result = {"tester": report, "launch": {"state": "not-checked"}}
    if tester is None:
        return result
    if (tester.get("name"), tester.get("phoneNumber")) != (tester_name, owner) or tester.get(
        "agentId"
    ) not in (agent_id, agent):
        report["state"] = "wrong-resource"
        return result
    invite = tester.get("inviteStatus")
    report["state"] = invite.lower() if invite in ("ACCEPTED", "PENDING", "DECLINED") else "unverified"
    if invite != "ACCEPTED":
        return result

    launch_name = f"brands/{brand}/agents/{agent_id}/launch"
    launch, report = _read_json(session, f"{_MANAGEMENT}/{launch_name}")
    result["launch"] = report
    if launch is None:
        return result
    if launch.get("name") != launch_name:
        report["state"] = "wrong-resource"
        return result
    detail = launch.get("rcsBusinessMessaging")
    states = detail.get("launchDetails") if type(detail) is dict else None
    if type(states) is not dict:
        report["state"] = "invalid-response"
    else:
        report["state"] = (
            "tester-only"
            if all(
                type(row) is dict and row.get("launchState") == "LAUNCH_STATE_UNLAUNCHED"
                for row in states.values()
            )
            else "not-tester-only"
        )
    return result


def inspect_readiness(config, database, account_id, *, check_provider=False):
    """Inspect the saved owner route without starting the worker or updating authority."""
    result: dict[str, Any] = {
        "route": "unconfigured",
        "account": "journal-missing",
        "provider": "not-checkable" if check_provider else "not-requested",
        "handset_delivery": "unverified",
    }
    if not database.is_file():
        return result
    with read_connection(database, timeout=0.5) as db:
        owner = db.execute(
            "SELECT owner,enabled,provisioned,sms_provider FROM accounts WHERE id=?", (account_id,)
        ).fetchone()
    if owner is None or owner["sms_provider"] not in {"bandwidth", "twilio"}:
        result["account"] = "owner-phone-account-missing"
        return result
    result.update(
        account="owner-phone-account", enabled=bool(owner["enabled"]), provisioned=bool(owner["provisioned"])
    )
    entries = config.get("rbm", {})
    if type(entries) is not dict:
        return result | {"route": "invalid"}
    if account_id not in entries:
        return result
    route = entries[account_id]
    if type(route) is not dict:
        return result | {"route": "invalid"}
    agent, brand, region = route.get("agent"), route.get("brand_id"), route.get("region")
    phone = owner["owner"]
    if (
        type(brand) is not str
        or not _BRAND.fullmatch(brand)
        or type(region) is not str
        or not valid_rbm_address(agent, phone, region)
    ):
        return result | {"route": "invalid"}
    credential = _configured_secret(route, "service_account_env")
    webhook_key = _configured_secret(route, "webhook_token_env")
    result.update(
        route="configured",
        service_account="present" if credential else "missing",
        callback_token="valid" if valid_rbm_webhook_token(webhook_key) else "unavailable",
    )
    if not check_provider:
        return result
    if not credential:
        return result | {"provider": "service-account-missing"}
    try:
        sessions = RbmSessions(credential)
    except (ValueError, TypeError, RecursionError):
        return result | {"provider": "service-account-invalid"}
    try:
        authority = _read_tester_authority(sessions.management, agent, phone, brand)
        result.update(authority, provider="checked", capabilities={"state": "not-checked"})
        if authority["launch"]["state"] == "tester-only":
            body, report = _read_json(
                sessions.messages,
                f"https://{_HOSTS[region]}/v1/phones/{phone}/capabilities",
                params={"agentId": agent, "requestId": str(uuid4())},
            )
            if report.get("http_status") == 404:
                report["state"] = "reachability-unverified"
            if body is not None:
                features = body.get("features")
                report["state"] = (
                    "reachable"
                    if type(features) is list and all(type(feature) is str for feature in features)
                    else "invalid-response"
                )
            result["capabilities"] = report
        return result
    finally:
        sessions.close()


class _TokenSession(requests.Session):
    def request(self, method, url, *args, **kwargs):
        if args or method.upper() != "POST" or url != _TOKEN_URI:
            raise ValueError("invalid-rbm-token-request")
        kwargs["allow_redirects"] = False
        return super().request(method, url, **kwargs)


class RbmSessions:
    def __init__(self, encoded):
        from google.auth.transport.requests import AuthorizedSession, Request
        from google.oauth2.service_account import Credentials

        info = json.loads(encoded)
        if (
            type(info) is not dict
            or info.get("type") != "service_account"
            or info.get("token_uri") != _TOKEN_URI
            or info.get("universe_domain", "googleapis.com") != "googleapis.com"
        ):
            raise ValueError("invalid-rbm-service-account")
        try:
            credentials = [
                Credentials.from_service_account_info(info, scopes=[_SCOPE + scope])
                for scope in ("businesscommunications", "rcsbusinessmessaging")
            ]
        except (GoogleAuthError, ValueError, TypeError):
            raise ValueError("invalid-rbm-service-account") from None
        self.oauth = _TokenSession()
        self.oauth.trust_env = False
        self.management, self.messages = (
            AuthorizedSession(
                credential,
                refresh_status_codes=(),
                max_refresh_attempts=0,
                auth_request=Request(session=self.oauth),
            )
            for credential in credentials
        )
        for session in (self.management, self.messages):
            session.trust_env = False

    def close(self):
        for session in (self.management, self.messages, self.oauth):
            session.close()


class TesterCache:
    def __init__(self, store, scope, account_id):
        self.store, self.scope, self.account_id = store, scope, account_id
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS rbm_tester_cache ("
                "scope TEXT PRIMARY KEY, revision TEXT NOT NULL, checked REAL NOT NULL, expires REAL NOT NULL, "
                "input_since REAL)"
            )
            if "input_since" not in {
                column[1] for column in db.execute("PRAGMA table_info(rbm_tester_cache)")
            }:
                db.execute("ALTER TABLE rbm_tester_cache ADD COLUMN input_since REAL")
                db.execute("UPDATE rbm_tester_cache SET input_since=checked")
            db.execute(
                "CREATE TABLE IF NOT EXISTS rbm_launch_events ("
                "scope TEXT NOT NULL, region TEXT NOT NULL, sent_at REAL NOT NULL, version INTEGER NOT NULL, "
                "PRIMARY KEY(scope, region))"
            )

    def lookup(self, *, _db=None):
        with self.store.db(timeout=0.5) if _db is None else nullcontext(_db) as db:
            now = self.store.clock()
            row = db.execute(
                "SELECT revision,expires,input_since FROM rbm_tester_cache "
                "WHERE scope=? AND checked<=? AND expires>?",
                (self.scope, now, now),
            ).fetchone()
        return tuple(row) if row else None

    def _launch_version(self, db):
        return db.execute(
            "SELECT COALESCE(SUM(version),0) FROM rbm_launch_events WHERE scope=?", (self.scope,)
        ).fetchone()[0]

    def launch_version(self):
        with self.store.db(timeout=0.5) as db:
            return self._launch_version(db)

    def _retire(self, db):
        # Preserve proof that this route had authority across process restarts.
        db.execute("UPDATE rbm_tester_cache SET expires=MIN(expires,checked) WHERE scope=?", (self.scope,))

    def _row(self, db):
        return db.execute(
            "SELECT revision,checked,expires,input_since FROM rbm_tester_cache WHERE scope=?", (self.scope,)
        ).fetchone()

    def _has_history(self, db):
        # Older builds deleted retired cache rows. Existing RCS work still
        # proves that this account has used the transport before.
        return db.execute(
            "SELECT EXISTS(SELECT 1 FROM receipts WHERE account_id=? AND rcs_sent_at IS NOT NULL) "
            "OR EXISTS(SELECT 1 FROM tasks WHERE account_id=? AND native_message_id IS NOT NULL)",
            (self.account_id, self.account_id),
        ).fetchone()[0]

    def discard_input(self, owner, receipt, text, arrived, sent_at):
        with self.store.db(timeout=1) as db:
            db.execute("BEGIN IMMEDIATE")
            now = self.store.clock()
            previous = self._row(db)
            if previous is None:
                if self._launch_version(db) == 0 and not self._has_history(db):
                    return False
            elif previous["checked"] <= now < previous["expires"] and (
                previous["input_since"] is None or min(arrived, sent_at) > previous["input_since"]
            ):
                return False
            recorded = db.execute(
                "INSERT OR IGNORE INTO receipts(account_id,event_id,digest,created) "
                "SELECT id,?,?,? FROM accounts WHERE id=? AND owner=? AND sms_provider!='local'",
                (receipt, hashlib.sha256(text.encode()).hexdigest(), arrived, self.account_id, owner),
            ).rowcount
            if recorded:
                db.execute(
                    "INSERT INTO activity(account_id,event,detail,created) VALUES(?,?,?,?)",
                    (
                        self.account_id,
                        "rcs-stale-input",
                        encode({"source": receipt, "reason": "tester-authority-gap"}),
                        now,
                    ),
                )
            return True

    def invalidate_launch(self, region, sent_at):
        with self.store.db(timeout=1) as db:
            db.execute("BEGIN IMMEDIATE")
            if sent_at > self.store.clock() + 30:
                return
            changed = db.execute(
                "INSERT INTO rbm_launch_events(scope,region,sent_at,version) VALUES(?,?,?,1) "
                "ON CONFLICT(scope,region) DO UPDATE SET sent_at=excluded.sent_at,version=version+1 "
                "WHERE excluded.sent_at>sent_at",
                (self.scope, region, sent_at),
            ).rowcount
            if changed:
                self._retire(db)

    def update(self, accepted, launch_version):
        with self.store.db(timeout=1) as db:
            db.execute("BEGIN IMMEDIATE")
            if self._launch_version(db) != launch_version:
                return False
            now = self.store.clock()
            if not accepted:
                self._retire(db)
                return False
            previous = self._row(db)
            if previous is not None and previous["checked"] <= now < previous["expires"]:
                revision, input_since = previous["revision"], previous["input_since"]
            else:
                revision = secrets.token_hex(16)
                if previous is not None:
                    input_since = max(now, previous["checked"], previous["input_since"] or now)
                else:
                    input_since = now if launch_version or self._has_history(db) else None
            db.execute(
                "INSERT INTO rbm_tester_cache(scope,revision,checked,expires,input_since) VALUES(?,?,?,?,?) "
                "ON CONFLICT(scope) DO UPDATE SET revision=excluded.revision, checked=excluded.checked, "
                "expires=excluded.expires, input_since=excluded.input_since",
                (self.scope, revision, now, now + _VALID_SECONDS, input_since),
            )
            return True


class ConfiguredRbm(RbmChannel):
    def __init__(self, store, account, route, *, worker=False, local_token_store=None):
        from .rbm_webhook import RbmHttp

        brand = route.get("brand_id")
        if type(brand) is not str or not _BRAND.fullmatch(brand) or type(route.get("region")) is not str:
            raise ValueError("invalid-rbm-brand")
        self._cache = TesterCache(
            store,
            identity(account["id"], account["owner"], brand, route["agent"], route["region"]),
            account["id"],
        )
        self._refresh_at = float("-inf")
        self._sessions = None
        self._local_token_store = local_token_store
        self._brand = brand
        super().__init__(
            route["agent"],
            account["owner"],
            region=route["region"],
            webhook_token=_secret(route, "webhook_token_env"),
            tester_grant=self._cached_grant,
            post=self._post_message,
            clock=lambda: store.clock(),
            submission_observer=lambda operation, record: store.record_sms_boundary(
                account["id"], operation, record, provider="google-rbm"
            ),
        )
        if worker:
            self._sessions = RbmSessions(_secret(route, "service_account_env"))
        self.webhook = RbmHttp(self, store, account["id"], on_agent_event=self.launch_event)

    def close(self):
        if self._sessions is not None:
            self._sessions.close()

    def _cached_grant(self, agent, owner):
        value = self._cache.lookup()
        return RbmTesterGrant(agent, owner, "ACCEPTED", *value) if value else None

    def _discard_during_gap(self, account_id, receipt, text, arrived, sent_at):
        return account_id == self._cache.account_id and self._cache.discard_input(
            self.owner, receipt, text, arrived, sent_at
        )

    def launch_event(self, event):
        if (event.get("agentId"), event.get("brandId")) != (self.agent, self._brand):
            return
        region, identifier = event.get("regionId"), event.get("eventId")
        if (
            type(region) is not str
            or (match := _LAUNCH_REGION.fullmatch(region)) is None
            or type(identifier) is not str
            or not 1 <= len(identifier) <= 256
            or event.get("newLaunchState") not in _LAUNCH_STATES
        ):
            return
        sent_at = parse_provider_time(event.get("sendTime"))
        if sent_at is not None:
            self._cache.invalidate_launch(match[1], sent_at)

    def refresh_if_due(self, *, force=False):
        if self._sessions is None:
            return False
        now = self._clock()
        if not force and now < self._refresh_at:
            return False
        self._refresh_at = now + _REFRESH_SECONDS
        try:
            launch_version = self._cache.launch_version()
        except sqlite3.OperationalError:
            return False
        evidence = _read_tester_authority(self._sessions.management, self.agent, self.owner, self._brand)
        accepted = evidence["launch"]["state"] == "tester-only"
        try:
            return self._cache.update(accepted, launch_version)
        except sqlite3.OperationalError:
            return False

    def _check_message_submission(self, message_id):
        store, account_id = self._cache.store, self._cache.account_id
        try:
            with store.db(timeout=0.5) as db:
                db.execute("BEGIN")
                task = db.execute(
                    "SELECT t.id,t.account_id,t.kind,t.lease,json_extract(t.args,'$.messages_binding') AS binding, "
                    "json_extract(t.args,'$.company_checkin') AS checkin,a.preferences "
                    "FROM tasks t JOIN accounts a ON t.account_id=a.id "
                    "WHERE t.account_id=? AND t.native_message_id=? AND t.kind='sms' AND t.stage='issuing'",
                    (account_id, message_id),
                ).fetchone()
                grant = self._cache.lookup(_db=db)
                if (
                    task is None
                    or grant is None
                    or task["binding"] != self._binding(grant[0])
                    or not store.current(task, _db=db)
                ):
                    raise ProviderError("rcs-binding-refused")
                if task["checkin"] is not None:
                    from .company_controls import dispatch_allowed

                    if not dispatch_allowed(
                        db,
                        account_id,
                        json.loads(task["checkin"]),
                        store.clock(),
                        json.loads(task["preferences"]),
                        messages_binding=task["binding"],
                    ):
                        raise ProviderError("contact-revoked")
                privacy.require_google_reply_current(db, self._local_token_store, account_id)
        except sqlite3.OperationalError:
            raise ProviderError("rcs-dispatch-unavailable", retryable=True) from None

    def _post_message(self, url, **kwargs):
        if self._sessions is None:
            raise ProviderError("rbm-worker-required")
        message_id = kwargs["params"]["messageId"]

        def check_authority(request):
            # AuthorizedSession refreshes credentials before Requests prepares its auth.
            self._check_message_submission(message_id)
            return request

        try:
            return self._sessions.messages.post(url, auth=check_authority, **kwargs)
        except GoogleAuthError:
            raise ProviderError("rbm-auth-unavailable", uncertain=True) from None

    def submit(self, expected, operation, body, authorize):
        if self._sessions is None or not self.current(expected) or not self.refresh_if_due(force=True):
            return False
        return super().submit(expected, operation, body, authorize)


def channels(store, config, role, *, local_token_store=None):
    if role is None:
        return {}
    entries = config.get("rbm", {})
    if type(entries) is not dict:
        raise ValueError("invalid-rbm-configuration")
    result = {}
    try:
        for account_id, entry in entries.items():
            if type(entry) is not dict:
                raise ValueError("invalid-rbm-configuration")
            result[account_id] = ConfiguredRbm(
                store,
                store.account(account_id),
                entry,
                worker=role == "worker",
                local_token_store=local_token_store,
            )
    except (ValueError, KeyError, OSError, sqlite3.Error):
        for channel in result.values():
            channel.close()
        raise
    return result

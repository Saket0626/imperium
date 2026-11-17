"""Optional owner-only voice wiring over the pilot's shared account state.

No listener or paid call starts on construction. Voice actions always enter the
existing exact SMS approval queue; the model never executes a connector here.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import time

from ..text_channel import TwilioWebhook
from .contracts import ProviderError
from .profiles import effective_profile, parse_preference_command
from .engine import validate_arguments
from .policy import contact_decision, parse_contact_request
from .store import encode, utc
from .voice import TwilioVoiceAdapter


_CALL = re.compile(r"CA[0-9a-fA-F]{32}")
_OPERATION = re.compile(r"[a-f0-9]{32}")
_EVENT = re.compile(r"voice:[a-f0-9]{64}")
_ROUTES = {
    "/voice/inbound": re.compile(r"(?:operation=[a-f0-9]{32})?"),
    "/voice/auth": re.compile(r"call=CA[0-9a-fA-F]{32}"),
    "/voice/turn": re.compile(r"call=CA[0-9a-fA-F]{32}&turn=[1-9][0-9]{0,2}"),
    "/voice/result": re.compile(r"call=CA[0-9a-fA-F]{32}&turn=[1-9][0-9]{0,2}"),
    "/voice/status": re.compile(r"(?:operation=[a-f0-9]{32})?"),
}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS voice_sessions (
 account_id TEXT NOT NULL, call_sid TEXT NOT NULL, capability TEXT NOT NULL,
 epoch INTEGER NOT NULL, expires REAL NOT NULL, PRIMARY KEY(account_id,call_sid));
CREATE TABLE IF NOT EXISTS voice_pins (
 account_id TEXT PRIMARY KEY, call_sid TEXT, epoch INTEGER NOT NULL,
 salt TEXT NOT NULL, digest TEXT NOT NULL, expires REAL NOT NULL,
 consumed INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS voice_events (
 account_id TEXT NOT NULL, event_id TEXT NOT NULL, call_sid TEXT NOT NULL,
 sequence INTEGER NOT NULL, created REAL NOT NULL, PRIMARY KEY(account_id,event_id));
CREATE TABLE IF NOT EXISTS voice_bridge_turns (
 account_id TEXT NOT NULL, event_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
 state TEXT NOT NULL, reply TEXT, action_id TEXT, created REAL NOT NULL,
 PRIMARY KEY(account_id,event_id));
CREATE TABLE IF NOT EXISTS voice_call_budget (
 account_id TEXT NOT NULL, operation TEXT NOT NULL, created REAL NOT NULL,
 PRIMARY KEY(account_id,operation));
CREATE TABLE IF NOT EXISTS voice_status_receipts (
 account_id TEXT NOT NULL, call_sid TEXT NOT NULL, status TEXT NOT NULL,
 PRIMARY KEY(account_id,call_sid,status));
CREATE TABLE IF NOT EXISTS voice_billing (
 account_id TEXT NOT NULL, call_sid TEXT NOT NULL, usage_id INTEGER NOT NULL,
 PRIMARY KEY(account_id,call_sid));
"""


def voice_event_id(account_sid, call_sid, sequence):
    """The same stable identity used by TwilioVoiceAdapter."""
    return "voice:" + hashlib.sha256(f"{account_sid}:{call_sid}:{sequence}".encode()).hexdigest()


class VoiceRuntime:
    """One configured account, injected provider transport, and shared pilot.

    ``issue_pin`` and ``dial`` are local owner-management APIs, never HTTP routes.
    Fixed destination, current grants, contact policy, and a zero-default daily
    call allowance apply before dialing. Inbound calls require their own grant.
    """

    def __init__(
        self,
        pilot,
        account_id,
        database,
        *,
        public_base_url,
        validate,
        create,
        fetch,
        calls_per_24h=0,
        max_call_seconds=300,
        turn_timeout_seconds=60,
        close_transport=None,
    ):
        if type(calls_per_24h) is not int or not 0 <= calls_per_24h <= 100:
            raise ValueError("invalid-voice-call-limit")
        self.pilot, self.store, self.account_id = pilot, pilot.store, account_id
        self.binding = self.store.account(account_id)
        self.calls_per_24h, self.max_call_seconds = calls_per_24h, max_call_seconds
        self._close_transport = close_transport
        with self.store.db() as db:
            db.executescript(_SCHEMA)
        self.adapter = TwilioVoiceAdapter(
            database,
            account_sid=self.binding["provider_account"],
            owner_number=self.binding["owner"],
            service_number=self.binding["number"],
            public_base_url=public_base_url,
            validate=validate,
            create=create,
            fetch=fetch,
            authorized=self.authorized,
            verify_pin=self.verify_pin,
            handle_turn=self.handle_turn,
            clock=self.store.clock,
            turn_timeout=turn_timeout_seconds,
            max_call_seconds=max_call_seconds,
            max_parallel_turns=1,
        )

    def _account(self, db):
        row = db.execute("SELECT * FROM accounts WHERE id=?", (self.account_id,)).fetchone()
        if not row or not row["enabled"] or not row["provisioned"]:
            return None
        if any(row[key] != self.binding[key] for key in ("owner", "number", "provider_account")):
            return None
        return row

    def _grant(self, db, capability):
        row = db.execute(
            "SELECT constraints_json FROM grants WHERE account_id=? AND capability=? AND expires>?",
            (self.account_id, capability, self.store.clock()),
        ).fetchone()
        if row is None:
            return False
        args = {"to": self.binding["owner"], "from": self.binding["number"]}
        constraints = json.loads(row[0])
        return all(
            args.get(key) in expected if isinstance(expected, list) else args.get(key) == expected
            for key, expected in constraints.items()
        )

    def authorized(self, identity, operation):
        if type(identity) is not str:
            return False
        if _OPERATION.fullmatch(identity) and operation == "voice.outbound":
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                account = self._account(db)
                if not account or not self._grant(db, "voice.outbound"):
                    return False
                if not contact_decision(
                    json.loads(account["preferences"]), self.store.clock(), channel="voice"
                )["allowed"]:
                    return False
                existing = db.execute(
                    "SELECT 1 FROM voice_call_budget WHERE account_id=? AND operation=?",
                    (self.account_id, identity),
                ).fetchone()
                used = db.execute(
                    "SELECT COUNT(*) FROM voice_call_budget WHERE account_id=? AND created>=?",
                    (self.account_id, self.store.clock() - 86400),
                ).fetchone()[0]
                if self.calls_per_24h == 0 or (not existing and used >= self.calls_per_24h):
                    return False
                changed = db.execute(
                    "INSERT OR IGNORE INTO voice_call_budget VALUES(?,?,?)",
                    (self.account_id, identity, self.store.clock()),
                ).rowcount
                if changed:
                    db.execute(
                        "INSERT INTO usage(account_id,task_id,provider,units,unit,outcome,created) "
                        "VALUES(?,?,'twilio-voice-attempt',1,'call','reserved',?)",
                        (self.account_id, identity, self.store.clock()),
                    )
                return True
        if not _CALL.fullmatch(identity):
            return False
        if operation == "voice.audit":
            with self.store.db() as db:
                return bool(self._account(db) and self._grant(db, "voice.audit"))
        opening = operation in {"voice.inbound", "voice.outbound"}
        if not opening and operation not in {"voice.authenticate", "voice.turn", "voice.reply"}:
            return False
        with self.store.db() as db:
            # Ongoing checks are read-only: current() is also called while a
            # shared-store proposal transaction holds the write lock.
            if opening:
                db.execute("BEGIN IMMEDIATE")
            account = self._account(db)
            if not account:
                return False
            session = db.execute(
                "SELECT * FROM voice_sessions WHERE account_id=? AND call_sid=?",
                (self.account_id, identity),
            ).fetchone()
            if session:
                return bool(
                    session["epoch"] == account["epoch"]
                    and session["expires"] > self.store.clock()
                    and (not opening or session["capability"] == operation)
                    and self._grant(db, session["capability"])
                )
            if not opening or not self._grant(db, operation):
                return False
            db.execute(
                "INSERT INTO voice_sessions VALUES(?,?,?,?,?)",
                (
                    self.account_id,
                    identity,
                    operation,
                    account["epoch"],
                    self.store.clock() + self.max_call_seconds,
                ),
            )
            return True

    def issue_pin(self, *, call_sid=None, lifetime=300):
        """Return a new six-digit PIN once; store only a salted stretched digest."""
        if (call_sid is not None and (type(call_sid) is not str or not _CALL.fullmatch(call_sid))) or (
            type(lifetime) is not int or not 30 <= lifetime <= 600
        ):
            raise ValueError("invalid-voice-pin-request")
        digits, salt = f"{secrets.randbelow(1_000_000):06d}", secrets.token_hex(16)
        digest = self._pin_digest(salt, digits)
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self._account(db)
            if not account or not any(self._grant(db, op) for op in ("voice.inbound", "voice.outbound")):
                raise ProviderError("voice-permission-denied")
            if call_sid:
                session = db.execute(
                    "SELECT * FROM voice_sessions WHERE account_id=? AND call_sid=?",
                    (self.account_id, call_sid),
                ).fetchone()
                if (
                    not session
                    or session["epoch"] != account["epoch"]
                    or session["expires"] <= self.store.clock()
                ):
                    raise ProviderError("voice-unknown-call")
            db.execute(
                "INSERT OR REPLACE INTO voice_pins VALUES(?,?,?,?,?,?,0,0)",
                (self.account_id, call_sid, account["epoch"], salt, digest, self.store.clock() + lifetime),
            )
        return digits

    def _pin_digest(self, salt, digits):
        return hashlib.pbkdf2_hmac(
            "sha256", (self.account_id + ":" + digits).encode(), bytes.fromhex(salt), 150_000
        ).hex()

    def verify_pin(self, call_sid, digits):
        if type(digits) is not str or not re.fullmatch(r"[0-9]{6}", digits):
            return False
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self._account(db)
            pin = db.execute("SELECT * FROM voice_pins WHERE account_id=?", (self.account_id,)).fetchone()
            session = db.execute(
                "SELECT * FROM voice_sessions WHERE account_id=? AND call_sid=?", (self.account_id, call_sid)
            ).fetchone()
            if (
                not account
                or not pin
                or not session
                or pin["consumed"]
                or pin["attempts"] >= 5
                or pin["epoch"] != account["epoch"]
                or session["epoch"] != account["epoch"]
                or min(pin["expires"], session["expires"]) <= self.store.clock()
                or pin["call_sid"] not in (None, call_sid)
                or not self._grant(db, session["capability"])
            ):
                return False
            passed = hmac.compare_digest(pin["digest"], self._pin_digest(pin["salt"], digits))
            db.execute(
                "UPDATE voice_pins SET attempts=attempts+1,consumed=?,call_sid=CASE WHEN ? THEN ? "
                "ELSE call_sid END WHERE account_id=?",
                (int(passed), int(passed), call_sid, self.account_id),
            )
            return passed

    def note_turn(self, call_sid, sequence):
        """Record signed routing provenance; transcript waits for the adapter's PIN fence."""
        event_id = voice_event_id(self.binding["provider_account"], call_sid, sequence)
        with self.store.db() as db:
            db.execute(
                "INSERT OR IGNORE INTO voice_events VALUES(?,?,?,?,?)",
                (self.account_id, event_id, call_sid, sequence, self.store.clock()),
            )
        return event_id

    def _control_reply(self, text, account):
        if re.fullmatch(r"(?is)remember\s+([^:]{1,80}):\s*(.{1,2000})", text) or text.lower().startswith(
            "forget "
        ):
            return "To change saved memory, send Remember name: fact or Forget name by SMS. I use that same memory here."
        if text.upper() in {"STOP", "START", "HELP", "STATUS"} or re.fullmatch(
            r"(?i)(approve|cancel|status)\s+[a-f0-9]{32}", text
        ):
            return "Send that control command by SMS. Voice requests for actions need the exact SMS approval before they run."
        if parse_contact_request(text, self.store.clock(), account["timezone"]) is not None:
            return (
                "To change contact preferences, send this request by SMS or use your local account controls."
            )
        return None

    def handle_turn(self, text, event_id, current):
        if type(text) is not str or not 1 <= len(text.strip()) <= 2000 or not _EVENT.fullmatch(event_id):
            raise ProviderError("voice-invalid-turn")
        text = text.strip()
        fingerprint = hashlib.sha256(text.encode()).hexdigest()
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self._account(db)
            provenance = db.execute(
                "SELECT * FROM voice_events WHERE account_id=? AND event_id=?", (self.account_id, event_id)
            ).fetchone()
            if not account or not provenance or not current():
                raise ProviderError("voice-turn-interrupted")
            existing = db.execute(
                "SELECT * FROM voice_bridge_turns WHERE account_id=? AND event_id=?",
                (self.account_id, event_id),
            ).fetchone()
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise ProviderError("voice-turn-conflict")
                if existing["state"] == "completed":
                    return existing["reply"]
                raise ProviderError("voice-turn-already-started")
            db.execute(
                "INSERT INTO voice_bridge_turns VALUES(?,?,?,'running',NULL,NULL,?)",
                (self.account_id, event_id, fingerprint, self.store.clock()),
            )
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,'user',?,?)",
                (self.account_id, event_id, text, self.store.clock()),
            )
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'voice-turn-received',?,?)",
                (
                    self.account_id,
                    encode(
                        {
                            "event_id": event_id,
                            "call_sid": provenance["call_sid"],
                            "sequence": provenance["sequence"],
                        }
                    ),
                    self.store.clock(),
                ),
            )
        action_id = None
        try:
            if not current():
                raise ProviderError("voice-turn-interrupted")
            preferences = json.loads(account["preferences"])
            presentation = parse_preference_command(text, preferences, channel="voice")
            if presentation is not None:
                if presentation["kind"] == "update":
                    self.store.set_preferences(
                        self.account_id,
                        {"communication": presentation["preferences"]["communication"]},
                        source=event_id,
                        expected_epoch=account["epoch"],
                    )
                reply = presentation["reply"]
            elif text.lower().rstrip(".! ") in {"wait", "give me a second", "just listen"}:
                reply = "I'll pause here. Pending work hasn't been cancelled. What would you like changed?"
            else:
                reply = self._control_reply(text, account)
            if reply is None:
                if not current():
                    raise ProviderError("voice-turn-interrupted")
                if not self.store.reserve_reasoning(self.account_id, event_id, self.pilot.daily_model_calls):
                    raise ProviderError("reasoning-usage-limit")
                if not current():
                    raise ProviderError("voice-turn-interrupted")
                started = time.monotonic()
                history = self.store.history(self.account_id, event_id=event_id)
                if not history or history[-1]["role"] != "user" or history[-1]["content"] != text:
                    history.append({"role": "user", "content": text, "created": self.store.clock()})
                plan, usage = self.pilot.reasoner.respond(
                    history=history,
                    memories=self.store.memories(self.account_id),
                    capabilities=self.pilot.capabilities,
                    now=utc(self.store.clock()),
                    timezone=account["timezone"],
                    wording_profile=effective_profile(preferences, "voice"),
                    channel="voice",
                )
                self.store.record_usage(
                    {"account_id": self.account_id, "id": event_id},
                    "reasoning-tokens",
                    units=usage.get("total_tokens"),
                    unit="token",
                    outcome="completed",
                    latency_ms=(time.monotonic() - started) * 1000,
                )
                if not current():
                    raise ProviderError("voice-turn-interrupted")
                action = plan.get("action")
                if action is None:
                    reply = plan["reply"]
                else:
                    name, args = action["name"], action["arguments"]
                    if name not in self.pilot.capabilities:
                        raise ProviderError("unknown-capability")
                    validate_arguments(self.pilot.capabilities[name]["parameters"], args)
                    if len(name + encode(args)) > 1000:
                        reply = (
                            "That action is too long for the exact SMS review. Please shorten the request."
                        )
                    else:
                        action_id = self.store.propose_from_channel(
                            self.account_id, event_id, name, args, current=current, source="voice"
                        )
                        if action_id is None:
                            raise ProviderError("voice-turn-interrupted")
                        reply = (
                            "I've saved a proposal for SMS review. It has not run. "
                            "Approve the exact action by SMS; the review follows your contact preferences."
                        )
            if type(reply) is not str or not reply.strip() or len(reply) > 3000 or "\x00" in reply:
                raise ProviderError("voice-invalid-reply")
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                if not self._account(db) or not current():
                    raise ProviderError("voice-turn-interrupted")
                db.execute(
                    "INSERT INTO messages(account_id,event_id,role,content,created) VALUES(?,?,'assistant',?,?)",
                    (self.account_id, event_id, reply, self.store.clock()),
                )
                db.execute(
                    "UPDATE voice_bridge_turns SET state='completed',reply=?,action_id=? "
                    "WHERE account_id=? AND event_id=?",
                    (reply, action_id, self.account_id, event_id),
                )
            return reply
        except Exception:
            with self.store.db() as db:
                db.execute(
                    "UPDATE voice_bridge_turns SET state='interrupted',action_id=? "
                    "WHERE account_id=? AND event_id=? AND state='running'",
                    (action_id, self.account_id, event_id),
                )
            raise

    def record_status(self, evidence):
        state = evidence.data["status"]
        with self.store.db() as db:
            changed = db.execute(
                "INSERT OR IGNORE INTO voice_status_receipts VALUES(?,?,?)",
                (self.account_id, evidence.external_id, state),
            ).rowcount
            if changed or "provider_price" in evidence.data:
                db.execute(
                    "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'voice-provider-status',?,?)",
                    (self.account_id, encode(evidence.as_dict()), self.store.clock()),
                )
            # A read-only provider fetch can fill billing after a terminal
            # callback. Update one usage record per call instead of counting
            # repeated reconciliations as new calls or charges.
            duration = evidence.data.get("duration_seconds")
            if type(duration) not in (str, int) or not re.fullmatch(r"[0-9]{1,8}", str(duration)):
                duration = None
            else:
                duration = int(duration)
            cost, currency = evidence.data.get("provider_price"), evidence.data.get("provider_price_unit")
            if (
                type(cost) is not str
                or len(cost) > 64
                or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", cost)
                or type(currency) is not str
                or not re.fullmatch(r"[A-Za-z]{3}", currency)
            ):
                cost, currency = None, None
            if duration is not None or cost is not None:
                existing = db.execute(
                    "SELECT usage_id FROM voice_billing WHERE account_id=? AND call_sid=?",
                    (self.account_id, evidence.external_id),
                ).fetchone()
                if existing:
                    db.execute(
                        "UPDATE usage SET units=COALESCE(?,units),cost=COALESCE(?,cost),"
                        "currency=COALESCE(?,currency),outcome=? WHERE id=?",
                        (duration, cost, currency, state, existing[0]),
                    )
                else:
                    usage = db.execute(
                        "INSERT INTO usage(account_id,task_id,provider,units,unit,cost,currency,outcome,created) "
                        "VALUES(?,?,'twilio-voice',?,'second',?,?,?,?)",
                        (
                            self.account_id,
                            evidence.data.get("operation_id") or evidence.external_id,
                            duration,
                            cost,
                            currency,
                            state,
                            self.store.clock(),
                        ),
                    )
                    db.execute(
                        "INSERT INTO voice_billing VALUES(?,?,?)",
                        (self.account_id, evidence.external_id, usage.lastrowid),
                    )

    def dial(self, operation_id):
        evidence = self.adapter.outbound(operation_id)
        self.authorized(evidence.external_id, "voice.outbound")
        self.record_status(evidence)
        return evidence

    def reconcile(self, operation_id):
        evidence = self.adapter.reconcile(operation_id)
        self.record_status(evidence)
        return evidence

    def close(self):
        self.adapter.close()
        if self._close_transport:
            self._close_transport()


class VoiceServices:
    """Bounded signed WSGI routes plus local owner management for configured accounts."""

    _FORM_LIMIT = TwilioWebhook._FORM_LIMIT
    _FORM_TYPE = TwilioWebhook._FORM_TYPE
    _BAD_ESCAPE = TwilioWebhook._BAD_ESCAPE
    _read_form = TwilioWebhook._read_form

    def __init__(self, pilot, runtimes):
        self.pilot = pilot
        self.runtimes = {runtime.account_id: runtime for runtime in runtimes}
        if any(runtime.pilot is not pilot for runtime in self.runtimes.values()):
            raise ValueError("voice-pilot-binding-mismatch")
        self.application = self

    def issue_pin(self, account_id, *, call_sid=None, lifetime=300):
        return self.runtimes[account_id].issue_pin(call_sid=call_sid, lifetime=lifetime)

    def dial(self, account_id, operation_id):
        return self.runtimes[account_id].dial(operation_id)

    def reconcile(self, account_id, operation_id):
        return self.runtimes[account_id].reconcile(operation_id)

    def __call__(self, environ, start_response):
        status, content_type, body = self._dispatch(environ)
        headers = [("Content-Length", str(len(body))), ("Cache-Control", "no-store")]
        if content_type:
            headers.append(("Content-Type", content_type))
        if status.startswith("405"):
            headers.append(("Allow", "POST"))
        start_response(status, headers)
        return [body] if body else []

    def _dispatch(self, environ):
        path, query = environ.get("PATH_INFO", ""), environ.get("QUERY_STRING", "")
        if path not in _ROUTES or type(query) is not str or not _ROUTES[path].fullmatch(query):
            return "404 Not Found", None, b""
        if environ.get("REQUEST_METHOD") != "POST":
            return "405 Method Not Allowed", None, b""
        if not self._FORM_TYPE.fullmatch(environ.get("CONTENT_TYPE", "")):
            return "415 Unsupported Media Type", None, b""
        length = environ.get("CONTENT_LENGTH", "")
        if environ.get("HTTP_TRANSFER_ENCODING") or not re.fullmatch(r"[1-9][0-9]{0,7}", length):
            return "400 Bad Request", None, b""
        if int(length) > self._FORM_LIMIT:
            return "413 Payload Too Large", None, b""
        signature = environ.get("HTTP_X_TWILIO_SIGNATURE", "")
        if not re.fullmatch(r"[A-Za-z0-9+/=]{1,128}", signature):
            return "403 Forbidden", None, b""
        try:
            fields = self._read_form(environ["wsgi.input"], int(length))
        except (ValueError, OSError, KeyError):
            return "400 Bad Request", None, b""
        matches = [
            runtime
            for runtime in self.runtimes.values()
            if (
                fields.get("AccountSid") == runtime.binding["provider_account"]
                and (fields.get("From"), fields.get("To"))
                in {
                    (runtime.binding["owner"], runtime.binding["number"]),
                    (runtime.binding["number"], runtime.binding["owner"]),
                }
            )
        ]
        if len(matches) != 1:
            return "403 Forbidden", None, b""
        runtime = matches[0]
        url = runtime.adapter.base_url + path + ("?" + query if query else "")
        try:
            if runtime.adapter.validate(url, fields, signature) is not True:
                return "403 Forbidden", None, b""
            if path == "/voice/turn":
                call_sid, sequence = query[5:].split("&turn=")
                if fields.get("CallSid") != call_sid or not runtime.authorized(call_sid, "voice.turn"):
                    return "403 Forbidden", None, b""
                runtime.note_turn(call_sid, int(sequence))
            method = "authenticate" if path == "/voice/auth" else path.rsplit("/", 1)[1]
            result = getattr(runtime.adapter, method)(url, fields, signature)
            if path == "/voice/status":
                runtime.record_status(result)
                return "204 No Content", None, b""
            return "200 OK", "application/xml; charset=utf-8", result.encode("utf-8")
        except ProviderError:
            return "403 Forbidden", None, b""
        except Exception:
            return "503 Service Unavailable", None, b""

    def close(self):
        for runtime in self.runtimes.values():
            runtime.close()


def build_voice_services(pilot, config):
    """Build optional routes with the same Twilio credentials and HTTPS origin.

    Configuration never grants permission. No enabled voice account means an
    empty WSGI router; outgoing calls remain disabled unless an explicit positive
    account call allowance and current voice.outbound grant both exist.
    """
    from twilio.request_validator import RequestValidator
    from .config import secret, twilio_client

    configured = config.get("voice", {}).get("accounts", {})
    if type(configured) is not dict:
        raise ValueError("invalid-voice-accounts")
    runtimes = []
    try:
        for account_id, options in configured.items():
            if type(options) is not dict or type(options.get("enabled", False)) is not bool:
                raise ValueError("invalid-voice-account-options")
            if not options.get("enabled", False):
                continue
            account = pilot.store.account(account_id)
            provider = config.get("twilio", {}).get(account_id, {})
            if provider.get("account_sid") != account["provider_account"]:
                raise ValueError("voice-provider-account-mismatch")
            client = twilio_client(provider)
            try:
                runtime = VoiceRuntime(
                    pilot,
                    account_id,
                    Path(config["state_directory"]) / "voice" / (account_id + ".sqlite3"),
                    public_base_url=config.get("public_base_url", ""),
                    validate=RequestValidator(secret(provider, "auth_token_env")).validate,
                    create=client.calls.create,
                    fetch=lambda sid, client=client: client.calls(sid).fetch(),
                    calls_per_24h=options.get("calls_per_24h", 0),
                    max_call_seconds=options.get("max_call_seconds", 300),
                    turn_timeout_seconds=options.get("turn_timeout_seconds", 60),
                    close_transport=client.http_client.session.close,
                )
            except Exception:
                client.http_client.session.close()
                raise
            runtimes.append(runtime)
        return VoiceServices(pilot, runtimes)
    except Exception:
        for runtime in runtimes:
            runtime.close()
        raise

"""Optional owner-only voice wiring over the pilot's shared account state.

No listener or paid call starts on construction. Voice actions always enter the
existing exact SMS approval queue; the model never executes a connector here.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import hmac
import json
import math
from pathlib import Path
import re
import secrets

from ..text_channel import TwilioWebhook
from . import contacts
from .bandwidth_voice import BANDWIDTH_VOICE_PREFIX, BandwidthVoiceAdapter, dispatch_bandwidth_voice
from .company_controls import voice_capture_policy
from .contracts import ProviderError
from .policy import contact_decision
from .profiles import validate_communication
from .store import encode
from .voice_conversation import control_reply, respond as voice_respond
from .voice import TwilioVoiceAdapter, voice_journal_path


_OPERATION = re.compile(r"[a-f0-9]{32}")
_EVENT = re.compile(r"voice:[a-f0-9]{64}")
_ROUTES = {
    "/voice/inbound": re.compile(r"(?:operation=[a-f0-9]{32})?"),
    "/voice/auth": re.compile(r"call=CA[0-9a-fA-F]{32}"),
    "/voice/turn": re.compile(r"call=CA[0-9a-fA-F]{32}&turn=[1-9][0-9]{0,2}(?:&handoff=1)?"),
    "/voice/result": re.compile(r"call=CA[0-9a-fA-F]{32}&turn=[1-9][0-9]{0,2}(?:&poll=[1-8])?"),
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
 sequence INTEGER NOT NULL, created REAL NOT NULL, context_generation INTEGER,
 intake_timezone TEXT, prior_message_id INTEGER, provider_time REAL,
 PRIMARY KEY(account_id,event_id));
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
        validate=None,
        create=None,
        fetch=None,
        calls_per_24h=0,
        max_call_seconds=300,
        turn_timeout_seconds=60,
        close_transport=None,
        trial_mode=False,
        bandwidth=None,
    ):
        if type(calls_per_24h) is not int or not 0 <= calls_per_24h <= 100:
            raise ValueError("invalid-voice-call-limit")
        if bandwidth is not None and (calls_per_24h or trial_mode is not False):
            raise ValueError("invalid-bandwidth-voice-options")
        self.pilot, self.store, self.account_id = pilot, pilot.store, account_id
        self.binding = self.store.account(account_id)
        self.provider = "twilio" if bandwidth is None else "bandwidth"
        if self.binding["sms_provider"] != self.provider:
            raise ValueError("voice-provider-account-mismatch")
        self.calls_per_24h, self.max_call_seconds = calls_per_24h, max_call_seconds
        self._close_transport = close_transport
        with self.store.db() as db:
            db.executescript(_SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            for name, declaration in (
                ("context_generation", "INTEGER"),
                ("intake_timezone", "TEXT"),
                ("prior_message_id", "INTEGER"),
                ("provider_time", "REAL"),
            ):
                if name not in {row[1] for row in db.execute("PRAGMA table_info(voice_events)")}:
                    db.execute(f"ALTER TABLE voice_events ADD COLUMN {name} {declaration}")
        adapter_type = TwilioVoiceAdapter if bandwidth is None else BandwidthVoiceAdapter
        transport = (
            {"validate": validate, "create": create, "fetch": fetch}
            if bandwidth is None
            else bandwidth | {"speech_options": self.speech_options}
        )
        self.adapter = adapter_type(
            database,
            account_sid=self.binding["provider_account"],
            owner_number=self.binding["owner"],
            service_number=self.binding["number"],
            public_base_url=public_base_url,
            authorized=self.authorized,
            verify_pin=self.verify_pin,
            handle_turn=self.handle_turn,
            reply_authorized=self.reply_authorized,
            handoff_state=self.handoff_state,
            refresh_reply=self.refresh_reply,
            cache_replies=False,
            clock=self.store.clock,
            turn_timeout=turn_timeout_seconds,
            max_call_seconds=max_call_seconds,
            max_parallel_turns=1,
            trial_mode=trial_mode,
            **transport,
        )

    def _account(self, db):
        row = db.execute("SELECT * FROM accounts WHERE id=?", (self.account_id,)).fetchone()
        if not row or not row["enabled"] or not row["provisioned"]:
            return None
        if any(
            row[key] != self.binding[key] for key in ("owner", "number", "provider_account", "sms_provider")
        ):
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
        if self.provider == "bandwidth" and operation == "voice.outbound":
            return False
        if _OPERATION.fullmatch(identity) and operation == "voice.outbound":
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                account = self._account(db)
                if not account or not self._grant(db, "voice.outbound"):
                    return False
                _, muted, review_required = voice_capture_policy(self.store, self.account_id, db=db)
                if muted or review_required:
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
        if not self.adapter.call_pattern.fullmatch(identity):
            return False
        if operation == "voice.audit":
            with self.store.db() as db:
                return bool(self._account(db) and self._grant(db, "voice.audit"))
        opening = operation in {"voice.inbound", "voice.outbound"}
        if not opening and operation not in {"voice.authenticate", "voice.turn", "voice.reply"}:
            return False
        # Keep each ongoing lookup fresh, including a grant revoked after
        # the account read. Only the call-opening path needs a write transaction.
        transaction = self.store.db() if opening else self.store.read_db(snapshot=False)
        with transaction as db:
            # Ongoing checks are read-only: current() is also called while a
            # shared-store proposal transaction holds the write lock.
            if opening:
                db.execute("BEGIN IMMEDIATE")
            account = self._account(db)
            if not account:
                return False
            # Carrier speech cannot pass the shared-room transcript review step.
            _, muted, review_required = voice_capture_policy(self.store, self.account_id, db=db)
            if muted or review_required:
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
        if (
            call_sid is not None
            and (type(call_sid) is not str or not self.adapter.call_pattern.fullmatch(call_sid))
        ) or (type(lifetime) is not int or not 30 <= lifetime <= 600):
            raise ValueError("invalid-voice-pin-request")
        digits, salt = f"{secrets.randbelow(1_000_000):06d}", secrets.token_hex(16)
        digest = self._pin_digest(salt, digits)
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self._account(db)
            inbound = self._grant(db, "voice.inbound")
            outbound = self.provider == "twilio" and self._grant(db, "voice.outbound")
            if not account or not (inbound or outbound):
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

    def verify_pin_replay(self, call_sid, digits):
        if not re.fullmatch(r"[0-9]{6}", digits):
            return False
        with self.store.db() as db:
            account = self._account(db)
            pin = db.execute("SELECT * FROM voice_pins WHERE account_id=?", (self.account_id,)).fetchone()
        return bool(
            account
            and pin
            and pin["consumed"]
            and pin["call_sid"] == call_sid
            and pin["epoch"] == account["epoch"]
            and pin["expires"] > self.store.clock()
            and hmac.compare_digest(pin["digest"], self._pin_digest(pin["salt"], digits))
        )

    def reply_authorized(self, call_sid, sequence):
        if (
            type(call_sid) is not str
            or not self.adapter.call_pattern.fullmatch(call_sid)
            or type(sequence) is not int
            or not 1 <= sequence <= 100
        ):
            return False
        event_id = voice_event_id(self.binding["provider_account"], call_sid, sequence)
        from .presence import current_db

        with self.store.db() as db:
            db.execute("BEGIN")
            return bool(
                self._account(db)
                and self.pilot.google_reply_current(self.account_id, db)
                and db.execute(
                    "SELECT 1 FROM voice_bridge_turns WHERE account_id=? AND event_id=? AND state='completed'",
                    (self.account_id, event_id),
                ).fetchone()
                and current_db(db, self.account_id, event_id)
            )

    def speech_options(self, call_sid, sequence):
        """Read current settings and trusted presentation flags for this reply."""
        with self.store.db() as db:
            account = self._account(db)
            if not account:
                return None
            options = validate_communication(json.loads(account["preferences"]).get("communication", {}))
            evidence = {}
            if sequence is not None:
                event_id = voice_event_id(self.binding["provider_account"], call_sid, sequence)
                row = db.execute(
                    "SELECT detail FROM activity WHERE account_id=? AND task_id=? AND event='voice-presentation' "
                    "ORDER BY id DESC LIMIT 1",
                    (self.account_id, event_id),
                ).fetchone()
                if row:
                    evidence = json.loads(row["detail"])
        return options["voice"], evidence.get("apply_pronunciations") is True, evidence.get("style_preview")

    def handoff_state(self, call_sid, sequence):
        event_id = voice_event_id(self.binding["provider_account"], call_sid, sequence)
        return self.pilot.voice_handoff_state(self.account_id, event_id)

    def refresh_reply(self, call_sid, sequence):
        """Load the bound assistant reply or refresh its selected task status."""
        from .work_status import PENDING_REVIEWS_TARGET, VERSION, refresh, UNAVAILABLE

        event_id = voice_event_id(self.binding["provider_account"], call_sid, sequence)
        with self.store.db() as db:
            row = db.execute(
                "SELECT m.content,m.journal_reply,CASE WHEN m.journal_reply THEN ("
                "SELECT a.detail FROM activity a WHERE a.account_id=v.account_id "
                "AND a.task_id=v.event_id AND a.event='voice-presentation' ORDER BY a.id DESC LIMIT 1"
                ") END AS detail FROM voice_bridge_turns v LEFT JOIN messages m "
                "ON m.account_id=v.account_id AND m.event_id=v.event_id AND m.role='assistant' "
                "WHERE v.account_id=? AND v.event_id=? AND v.state='completed'",
                (self.account_id, event_id),
            ).fetchone()
        if row is None or row["journal_reply"] is None:
            return UNAVAILABLE
        if not row["journal_reply"]:
            return row["content"]
        try:
            snapshot = json.loads(row["detail"])["work_status"]
            if (
                snapshot.get("resolution") in {"ambiguous", "unavailable", "selection-changed"}
                and "task_id" not in snapshot
            ):
                return row["content"]  # A prepared clarification has no outcome to refresh.
            target_id = snapshot.get("home_draft_id", snapshot.get("task_id"))
            pending_reviews = (
                target_id is None and snapshot.get("version") == VERSION
                and snapshot.get("resolution") == "overview"
                and snapshot.get("status_target") == PENDING_REVIEWS_TARGET
            )
        except (AttributeError, KeyError, TypeError, ValueError):
            return UNAVAILABLE
        if pending_reviews:
            target_id = PENDING_REVIEWS_TARGET
        elif type(target_id) is not str or not _OPERATION.fullmatch(target_id):
            return UNAVAILABLE

        self.pilot.sync_google_disconnect(self.account_id)
        with self.store.db() as db:
            db.execute("BEGIN")
            saved = self._account(db)
            if saved is None:
                return UNAVAILABLE
            account = dict(saved)
            account["preferences"] = json.loads(account["preferences"])
            try:
                return refresh(self.store, db, account, event_id, target_id, channel="voice")[0]
            except ProviderError as error:
                if error.code != "work-status-context-changed":
                    raise
                return UNAVAILABLE

    def note_turn(self, call_sid, sequence, *, provider_time=None):
        """Record signed routing provenance; transcript waits for the adapter's PIN fence."""
        received_at = self.store.clock()
        if type(received_at) not in (int, float) or not math.isfinite(received_at):
            raise ProviderError("voice-intake-time-unavailable")
        event_id = voice_event_id(self.binding["provider_account"], call_sid, sequence)
        with self.store.db() as db:
            context = db.execute(
                "SELECT generation FROM company_state WHERE account_id=?", (self.account_id,)
            ).fetchone()
            intake_zone, prior_message_id = self.store.intake_context(self.account_id, db)
            db.execute(
                "INSERT OR IGNORE INTO voice_events"
                "(account_id,event_id,call_sid,sequence,created,context_generation,intake_timezone,prior_message_id,"
                "provider_time) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    self.account_id,
                    event_id,
                    call_sid,
                    sequence,
                    received_at,
                    context[0] if context else 0,
                    intake_zone,
                    prior_message_id,
                    provider_time,
                ),
            )
        return event_id

    def _control_reply(self, text, account):
        return control_reply(text, account, self.store.clock)

    def handle_turn(self, text, event_id, current):
        if type(text) is not str or not 1 <= len(text.strip()) <= 2000 or not _EVENT.fullmatch(event_id):
            raise ProviderError("voice-invalid-turn")
        text = text.strip()
        fingerprint = hashlib.sha256(text.encode()).hexdigest()
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self._account(db)
            provenance = db.execute(
                "SELECT v.* FROM voice_events v JOIN voice_sessions s USING(account_id,call_sid) "
                "WHERE v.account_id=? AND v.event_id=? AND s.expires>?",
                (self.account_id, event_id, self.store.clock()),
            ).fetchone()
            generation, muted, review_required = voice_capture_policy(self.store, self.account_id, db=db)
            if not account or not provenance or muted or review_required or not current():
                raise ProviderError("voice-turn-interrupted")
            existing = db.execute(
                "SELECT * FROM voice_bridge_turns WHERE account_id=? AND event_id=?",
                (self.account_id, event_id),
            ).fetchone()
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise ProviderError("voice-turn-conflict")
                if existing["state"] == "completed":
                    from .presence import current_db

                    if not current_db(db, self.account_id, event_id):
                        raise ProviderError("company-context-changed")
                    return existing["reply"]
                raise ProviderError("voice-turn-already-started")
            received_at = provenance["created"]
            if (
                type(received_at) not in (int, float)
                or not math.isfinite(received_at)
                or not 0 <= self.store.clock() - received_at < 86400
            ):
                raise ProviderError("voice-intake-time-unavailable")
            if any(
                provenance[key] is None
                for key in ("context_generation", "intake_timezone", "prior_message_id")
            ):
                raise ProviderError("voice-intake-context-unavailable")
            if provenance["context_generation"] != generation:
                raise ProviderError("voice-context-changed")
            db.execute(
                "INSERT INTO voice_bridge_turns VALUES(?,?,?,'running',NULL,NULL,?)",
                (self.account_id, event_id, fingerprint, self.store.clock()),
            )
            if self.provider == "bandwidth":
                db.execute(
                    "INSERT INTO receipts(account_id,event_id,digest,created,bandwidth_created_at) VALUES(?,?,?,?,?)",
                    (self.account_id, event_id, fingerprint, received_at, provenance["provider_time"]),
                )
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created,intake_timezone,prior_message_id) "
                "VALUES(?,?,'user',?,?,?,?)",
                (
                    self.account_id,
                    event_id,
                    text,
                    received_at,
                    provenance["intake_timezone"],
                    provenance["prior_message_id"],
                ),
            )
            from .revisions import prepare as prepare_revision
            from .work_status import capture_spoken_status

            prepare_revision(self.store, db, self.account_id, event_id, text, channel="voice")
            status_intake = (capture_spoken_status(self.store, db, account, event_id, text) or {}) | (
                contacts.capture_voice_answer(db, self.account_id, event_id, text, self.store.clock())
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
            account = dict(account)
            account["preferences"] = json.loads(account["preferences"])
            presentation_evidence: dict[str, object] = {}
            reply, action_id = voice_respond(
                self.pilot,
                self.account_id,
                text,
                event_id,
                account,
                current,
                fast=True,
                timings=presentation_evidence,
                pronunciation_playback=self.provider == "bandwidth",
                carrier_provider=self.provider,
                status_intake=status_intake,
            )
            with self.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                from .presence import current_db

                if not self._account(db) or not current() or not current_db(db, self.account_id, event_id):
                    raise ProviderError("voice-turn-interrupted")
                if question := presentation_evidence.pop("mail_recipient_question", None):
                    contacts.record_voice_question(db, account, event_id, question, reply, self.store.clock())
                fields: tuple[str, ...] = ("work_status", "model_guard", "model_error")
                if self.provider == "bandwidth":
                    fields += ("apply_pronunciations", "style_preview")
                details = {key: presentation_evidence[key] for key in fields if key in presentation_evidence}
                if details:
                    db.execute(
                        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,'voice-presentation',?,?)",
                        (self.account_id, event_id, encode(details), self.store.clock()),
                    )
                db.execute(
                    "INSERT INTO messages(account_id,event_id,role,content,created,journal_reply) "
                    "VALUES(?,?,'assistant',?,?,?)",
                    (self.account_id, event_id, reply, self.store.clock(), "work_status" in details),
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
            if self.provider == "bandwidth" and not changed:
                return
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
                        "VALUES(?,?,?,?,'second',?,?,?,?)",
                        (
                            self.account_id,
                            evidence.data.get("operation_id") or evidence.external_id,
                            self.provider + "-voice",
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
        if not isinstance(self.adapter, TwilioVoiceAdapter):
            raise ProviderError("voice-outbound-unavailable")
        evidence = self.adapter.outbound(operation_id)
        self.authorized(evidence.external_id, "voice.outbound")
        self.record_status(evidence)
        return evidence

    def reconcile(self, operation_id):
        if not isinstance(self.adapter, TwilioVoiceAdapter):
            raise ProviderError("voice-outbound-unavailable")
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
        self.bandwidth_runtimes = tuple(
            runtime for runtime in self.runtimes.values() if runtime.provider == "bandwidth"
        )
        self._streaming_account: str | None = None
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
        return self._respond(start_response, self._dispatch(environ))

    @staticmethod
    def _respond(start_response, result):
        status, content_type, body = result
        headers = [("Content-Length", str(len(body))), ("Cache-Control", "no-store")]
        if content_type:
            headers.append(("Content-Type", content_type))
        if status.startswith("405"):
            headers.append(("Allow", "POST"))
        start_response(status, headers)
        return [body] if body else []

    def bandwidth_ingress(self, options, *, on_authenticated=None, on_keypad_stop=None):
        """Return a dedicated loopback listener target for one Bandwidth owner."""
        if options is None:
            return None
        if type(options) is not dict or set(options) != {"account", "port"}:
            raise ValueError("invalid-bandwidth-voice-ingress")
        account, port = options["account"], options["port"]
        if type(account) is not str or type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("invalid-bandwidth-voice-ingress")
        runtime = self.runtimes.get(account)
        if runtime is None or runtime.provider != "bandwidth":
            raise ValueError("bandwidth-voice-ingress-account-required")

        def callback(environ, start_response):
            result = (
                dispatch_bandwidth_voice(
                    (runtime,), environ, on_authenticated=on_authenticated, on_keypad_stop=on_keypad_stop
                )
                if environ.get("REQUEST_METHOD") == "POST"
                else ("404 Not Found", None, b"")
            )
            return self._respond(start_response, result)

        return callback, port

    @contextmanager
    def mounted_bandwidth_ingress(self, options, *, private_port):
        """Open a dedicated media listener only when streaming is explicitly configured."""
        if type(options) is not dict or "streaming" not in options:
            yield self.bandwidth_ingress(options)
            return
        if set(options) != {"account", "port", "streaming"}:
            raise ValueError("invalid-bandwidth-voice-ingress")
        callbacks = {key: options[key] for key in ("account", "port")}
        self.bandwidth_ingress(callbacks)
        settings = options["streaming"]
        if (
            type(settings) is not dict
            or not {"port", "vosk_model"} <= set(settings) <= {"port", "vosk_model", "keypad_stop"}
            or type(settings.get("keypad_stop", False)) is not bool
            or type(settings["port"]) is not int
            or not 1 <= settings["port"] <= 65535
            or len({callbacks["port"], settings["port"], private_port}) != 3
            or type(settings["vosk_model"]) is not str
            or not settings["vosk_model"]
            or not Path(settings["vosk_model"]).is_dir()
            or self._streaming_account is not None
        ):
            raise ValueError("invalid-bandwidth-streaming-configuration")

        from vosk import Model

        from .bandwidth_streaming import BandwidthStreamIngress
        from .local_voice import OfflineRecognizer
        from .windows_phone_synth import WindowsPhoneSynthesizer

        runtime = self.runtimes[callbacks["account"]]
        model = Model(settings["vosk_model"])
        keypad_stop = settings.get("keypad_stop", False)
        with WindowsPhoneSynthesizer(trim_trailing_padding=True) as synthesize:
            synthesize.prepare()
            with BandwidthStreamIngress(
                runtime,
                settings["port"],
                decoder=lambda: OfflineRecognizer(model, include_word_confidence=True),
                synthesize=synthesize,
                keypad_stop=keypad_stop,
            ) as stream:
                self._streaming_account = runtime.account_id
                try:
                    yield self.bandwidth_ingress(
                        callbacks,
                        on_authenticated=stream.answer,
                        on_keypad_stop=stream.request_keypad_stop if keypad_stop else None,
                    )
                finally:
                    self._streaming_account = None

    def _dispatch(self, environ):
        path, query = environ.get("PATH_INFO", ""), environ.get("QUERY_STRING", "")
        if self.bandwidth_runtimes and path.startswith(BANDWIDTH_VOICE_PREFIX):
            runtimes = tuple(
                runtime
                for runtime in self.bandwidth_runtimes
                if runtime.account_id != self._streaming_account
            )
            if not runtimes:
                return "404 Not Found", None, b""
            return dispatch_bandwidth_voice(runtimes, environ)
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
                runtime.provider == "twilio"
                and fields.get("AccountSid") == runtime.binding["provider_account"]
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
                call_sid = query[5:].partition("&")[0]
                if fields.get("CallSid") != call_sid or not runtime.authorized(call_sid, "voice.turn"):
                    return "403 Forbidden", None, b""
                result = runtime.adapter.turn(url, fields, signature, note_turn=runtime.note_turn)
            else:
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
    """Build optional provider routes with the configured HTTPS origin.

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
            transport = options.get("provider", "twilio")
            journal = voice_journal_path(config["state_directory"], account_id, transport)
            voice_options = {
                "public_base_url": config.get("public_base_url", ""),
                "calls_per_24h": options.get("calls_per_24h", 0),
                "max_call_seconds": options.get("max_call_seconds", 300),
                "turn_timeout_seconds": options.get("turn_timeout_seconds", 60),
                "trial_mode": options.get("trial_mode", False),
            }
            if transport == "bandwidth":
                voice_options["public_base_url"] = options.get(
                    "public_base_url", voice_options["public_base_url"]
                )
                provider = config.get("bandwidth", {}).get(account_id, {})
                if (
                    provider.get("account_id") != account["provider_account"]
                    or account["sms_provider"] != transport
                ):
                    raise ValueError("voice-provider-account-mismatch")
                runtimes.append(
                    VoiceRuntime(
                        pilot,
                        account_id,
                        journal,
                        bandwidth={
                            "application_id": options.get("application_id"),
                            "callback_username": secret(options, "callback_username_env"),
                            "callback_password": secret(options, "callback_password_env"),
                        },
                        **voice_options,
                    )
                )
                continue
            if transport != "twilio" or account["sms_provider"] != transport:
                raise ValueError("voice-provider-account-mismatch")
            provider = config.get("twilio", {}).get(account_id, {})
            if provider.get("account_sid") != account["provider_account"]:
                raise ValueError("voice-provider-account-mismatch")
            client = twilio_client(provider)
            try:
                runtime = VoiceRuntime(
                    pilot,
                    account_id,
                    journal,
                    validate=RequestValidator(secret(provider, "auth_token_env")).validate,
                    create=client.calls.create,
                    fetch=lambda sid, client=client: client.calls(sid).fetch(),
                    close_transport=client.http_client.session.close,
                    **voice_options,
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

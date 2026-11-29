"""Named ordinary recall lanes layered on the monotonic focus boundary.

The existing focus serial remains the ONLY implicit work/contact/date/action
reference boundary. Lane recall is a separate, conservative model-history
predicate for fully presented, positively ordinary normal Studio dialogue.
"""

from dataclasses import dataclass, field
import hmac
import secrets
import threading

from .studio_conversation_focus import (
    current_serial,
    event_serial,
    reasoning_serial,
    _eligible,
    _serial,
    _time,
    MAX_SERIAL,
    REVIEW_SECONDS,
    TOKEN,
    ERRORS,
)
from .contracts import ProviderError
from .store import utc
from .voice_repeat import RepeatSource, ordinary_dialogue

VERSION = "studio-conversation-lanes-v1"
LANES = ("general", "work", "personal")
SCHEMA = """
CREATE TABLE IF NOT EXISTS normal_conversation_lanes (
 account_id TEXT NOT NULL REFERENCES accounts(id), lane TEXT NOT NULL CHECK(lane IN ('general','work','personal')),
 generation INTEGER NOT NULL CHECK(generation>0 AND generation<=9007199254740991), updated REAL NOT NULL,
 PRIMARY KEY(account_id,lane)
);
CREATE TABLE IF NOT EXISTS normal_conversation_lane_serials (
 account_id TEXT NOT NULL, serial INTEGER NOT NULL CHECK(serial>0 AND serial<=9007199254740991),
 lane TEXT NOT NULL, lane_generation INTEGER NOT NULL CHECK(lane_generation>0 AND lane_generation<=9007199254740991),
 epoch INTEGER NOT NULL, activated REAL NOT NULL, PRIMARY KEY(account_id,serial),
 FOREIGN KEY(account_id,lane) REFERENCES normal_conversation_lanes(account_id,lane)
);
CREATE INDEX IF NOT EXISTS normal_conversation_lane_lookup ON normal_conversation_lane_serials(account_id,lane,lane_generation,serial);
CREATE TABLE IF NOT EXISTS normal_conversation_lane_dialogue (
 account_id TEXT NOT NULL, event_id TEXT NOT NULL, serial INTEGER NOT NULL, epoch INTEGER NOT NULL, session_id TEXT NOT NULL,
 owner_message_id INTEGER NOT NULL, assistant_message_id INTEGER NOT NULL,
 presentation TEXT NOT NULL CHECK(presentation IN ('displayed','played')), marked REAL NOT NULL,
 PRIMARY KEY(account_id,event_id), FOREIGN KEY(account_id,serial) REFERENCES normal_conversation_lane_serials(account_id,serial)
);
"""


def _state(db, owner):
    serial = current_serial(db, owner)
    focus = db.execute(
        "SELECT epoch,updated FROM normal_conversation_focus WHERE account_id=?", (owner,)
    ).fetchone()
    rows = db.execute(
        "SELECT lane,generation,updated FROM normal_conversation_lanes WHERE account_id=?", (owner,)
    ).fetchall()
    values = {}
    for row in rows:
        if (
            row["lane"] not in LANES
            or not _serial(row["generation"])
            or row["generation"] == 0
            or not _time(row["updated"])
        ):
            raise ValueError("conversation-lanes-invalid")
        values[row["lane"]] = row["generation"]
    max_mapping = db.execute(
        "SELECT MAX(serial) FROM normal_conversation_lane_serials WHERE account_id=?", (owner,)
    ).fetchone()[0]
    if not rows:
        if max_mapping is not None:
            raise ValueError("conversation-lanes-invalid")
        return {
            "serial": serial,
            "lane": "general",
            "lane_generation": 0,
            "admitted": False,
            "epoch": None,
            "boundary": focus["updated"] if focus else None,
            "generations": values,
        }
    active = db.execute(
        "SELECT lane,lane_generation,epoch,activated FROM normal_conversation_lane_serials WHERE account_id=? AND serial=?",
        (owner, serial),
    ).fetchone()
    if (
        active is None
        or max_mapping != serial
        or focus is None
        or active["lane"] not in values
        or active["lane_generation"] != values[active["lane"]]
        or not _serial(active["epoch"])
        or not _time(active["activated"])
        or focus["epoch"] != active["epoch"]
        or focus["updated"] != active["activated"]
    ):
        raise ValueError("conversation-lanes-invalid")
    for lane, generation in values.items():
        if (
            db.execute(
                "SELECT 1 FROM normal_conversation_lane_serials WHERE account_id=? AND lane=? AND lane_generation=? AND serial<=? LIMIT 1",
                (owner, lane, generation, serial),
            ).fetchone()
            is None
        ):
            raise ValueError("conversation-lanes-invalid")
    return {
        "serial": serial,
        "lane": active["lane"],
        "lane_generation": active["lane_generation"],
        "admitted": True,
        "epoch": active["epoch"],
        "boundary": active["activated"],
        "generations": values,
    }


def _view(state, *, epoch, offline):
    return {
        "version": VERSION,
        "active_lane": state["lane"],
        "lane_generation": state["lane_generation"],
        "admitted": state["admitted"],
        "requires_reselect": state["admitted"] and state["epoch"] != epoch,
        "lanes": [{"lane": lane, "generation": state["generations"].get(lane, 0)} for lane in LANES],
        "offline_current_session_only": bool(offline),
    }


def read(session, scope, generation):
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            if not _eligible(session, scope, generation, db, session.store.clock()):
                return None
            return _view(_state(db, session.account_id), epoch=session.epoch, offline=session.owner_offline)
    except ERRORS + (AttributeError,):
        return None


def badge(session, db, scope):
    """Read only content-free current lane metadata from the final status snapshot.

    Unlike the reviewed switch, the label is available during ordinary busy
    media/model turns; it cannot change focus or authorize recall.
    """
    try:
        if (
            not _serial(scope)
            or session.crew_profile
            or session._carrier_live is not None
            or session._transport_live is None
            or session._active_session(db) is None
        ):
            return None
        now = session.store.clock()
        if not _time(now):
            return None
        owner = session.account_id
        account = db.execute(
            "SELECT enabled,provisioned,epoch,sms_provider FROM accounts WHERE id=?", (owner,)
        ).fetchone()
        origin = db.execute(
            "SELECT mode FROM studio_session_origins WHERE session_id=?", (session.id,)
        ).fetchone()
        company = db.execute(
            "SELECT generation,enabled,muted FROM company_state WHERE account_id=?", (owner,)
        ).fetchone()
        if (
            account is None
            or not account["enabled"]
            or not account["provisioned"]
            or account["epoch"] != session.epoch
            or account["sms_provider"] == "local"
            or origin is None
            or origin[0] != ("offline" if session.owner_offline else "normal")
            or (company["generation"] if company else 0) != scope
            or (company and (company["enabled"] or company["muted"]))
            or db.execute(
                "SELECT 1 FROM local_voice_sessions WHERE account_id=? AND id!=? AND expires>? LIMIT 1",
                (owner, session.id, now),
            ).fetchone()
        ):
            return None
        if (
            db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_sessions'").fetchone()
            and db.execute(
                "SELECT 1 FROM voice_sessions WHERE account_id=? AND expires>? LIMIT 1", (owner, now)
            ).fetchone()
        ):
            return None
        state = _state(db, owner)
        return {
            "version": "studio-conversation-lane-badge-v1",
            "scope": scope,
            "focus_serial": state["serial"],
            "lane": state["lane"],
            "lane_generation": state["lane_generation"],
            "admitted": state["admitted"],
            "requires_reselect": state["admitted"] and state["epoch"] != session.epoch,
            "offline": bool(session.owner_offline),
        }
    except ERRORS + (AttributeError,):
        return None


def _advance(db, owner, expected, epoch, now, *, operation, target=None):
    """Caller owns BEGIN IMMEDIATE. Errors after a write must roll back all.

    This single operation advances the *existing* global focus and (if used)
    its lane mapping. No separate focus update is permitted after lane use.
    """
    if (
        not db.in_transaction
        or not _serial(expected)
        or expected >= MAX_SERIAL
        or not _serial(epoch)
        or not _time(now)
        or operation not in {"switch", "fresh"}
    ):
        raise ProviderError("conversation-lane-changed")
    state = _state(db, owner)
    account = db.execute("SELECT epoch,enabled FROM accounts WHERE id=?", (owner,)).fetchone()
    if state["serial"] != expected or account is None or account["epoch"] != epoch or not account["enabled"]:
        raise ProviderError("conversation-lane-changed")
    if operation == "fresh" and not state["admitted"]:
        lane = None
        lane_generation = None
    else:
        lane = state["lane"] if operation == "fresh" else target
        if (
            lane not in LANES
            or operation == "switch"
            and state["admitted"]
            and lane == state["lane"]
            and state["epoch"] == epoch
        ):
            raise ProviderError("conversation-lane-changed")
        # For live carrier intake, the focus wall-clock boundary must not
        # regress or collide after named admission. Unknown/equal timestamps
        # already fail the existing carrier binding contract.
        if state["boundary"] is not None and (not _time(state["boundary"]) or now <= state["boundary"]):
            raise ProviderError("conversation-lane-clock-changed")
        prior = state["generations"].get(lane, 0)
        if operation == "fresh" and prior >= MAX_SERIAL:
            raise ProviderError("conversation-lane-changed")
        lane_generation = prior + 1 if operation == "fresh" or not prior else prior
        if not prior:
            db.execute(
                "INSERT INTO normal_conversation_lanes VALUES(?,?,?,?)", (owner, lane, lane_generation, now)
            )
        elif operation == "fresh":
            if (
                db.execute(
                    "UPDATE normal_conversation_lanes SET generation=?,updated=? WHERE account_id=? AND lane=? AND generation=?",
                    (lane_generation, now, owner, lane, prior),
                ).rowcount
                != 1
            ):
                raise ProviderError("conversation-lane-changed")
    if (
        db.execute(
            "INSERT INTO normal_conversation_focus(account_id,serial,epoch,updated) VALUES(?,?,?,?) "
            "ON CONFLICT(account_id) DO UPDATE SET serial=excluded.serial,epoch=excluded.epoch,updated=excluded.updated WHERE normal_conversation_focus.serial=?",
            (owner, expected + 1, epoch, now, expected),
        ).rowcount
        != 1
    ):
        raise ProviderError("conversation-lane-changed")
    if lane is not None:
        db.execute(
            "INSERT INTO normal_conversation_lane_serials VALUES(?,?,?,?,?,?)",
            (owner, expected + 1, lane, lane_generation, epoch, now),
        )
    return _state(db, owner)


def advance_fresh(db, owner, expected_serial, epoch, now):
    """Exact integration hook replacing the old focus-confirm CAS.

    Before first named admission the old behavior remains unchanged. Afterward
    fresh focus advances the active lane generation, not other lanes.
    """
    return _advance(db, owner, expected_serial, epoch, now, operation="fresh")


@dataclass(frozen=True)
class PendingLane:
    account_id: str
    session_id: str
    epoch: int
    scope: int
    generation: int
    serial: int
    source_lane: str
    source_generation: int
    target_lane: str
    target_generation: int
    token: str = field(repr=False)
    created: float
    expires: float
    _used: threading.Event = field(default_factory=threading.Event, repr=False, compare=False)


def preview(session, scope, generation, lane):
    if type(lane) is not str or lane not in LANES:
        return None
    try:
        with session.lock, session.store.read_db(timeout=0.05) as db:
            now = session.store.clock()
            if not _eligible(session, scope, generation, db, now) or not _time(now + REVIEW_SECONDS):
                return None
            state = _state(db, session.account_id)
            if (
                state["serial"] >= MAX_SERIAL
                or state["admitted"]
                and state["lane"] == lane
                and state["epoch"] == session.epoch
            ):
                return None
            if state["boundary"] is not None and (not _time(state["boundary"]) or now <= state["boundary"]):
                return None
            selected = state["generations"].get(lane, 1)
            pending = PendingLane(
                session.account_id,
                session.id,
                session.epoch,
                scope,
                generation,
                state["serial"],
                state["lane"],
                state["lane_generation"],
                lane,
                selected,
                secrets.token_hex(16),
                now,
                now + REVIEW_SECONDS,
            )
            return pending, {
                "version": VERSION,
                "token": pending.token,
                "scope": scope,
                "generation": generation,
                "expires_in": REVIEW_SECONDS,
                "from_lane": state["lane"],
                "from_generation": state["lane_generation"],
                "to_lane": lane,
                "to_generation": selected,
                "previous_dialogue_retained": True,
                "saved_facts_retained": True,
                "work_unchanged": True,
                "prior_serial_ordinary_studio_only": True,
                "offline_current_session_only": bool(session.owner_offline),
            }
    except ERRORS + (AttributeError,):
        return None


def confirm(session, pending, *, scope, generation, token, confirmed):
    unavailable = {"status": "unavailable"}
    if (
        type(pending) is not PendingLane
        or type(confirmed) is not bool
        or type(token) is not str
        or not TOKEN.fullmatch(token)
        or type(pending.token) is not str
        or not TOKEN.fullmatch(pending.token)
        or not hmac.compare_digest(token, pending.token)
        or (session.account_id, session.id, session.epoch)
        != (pending.account_id, pending.session_id, pending.epoch)
    ):
        return unavailable
    try:
        with session.lock:
            if pending._used.is_set():
                return unavailable
            pending._used.set()
            if (
                not confirmed
                or not _serial(scope)
                or not _serial(generation)
                or (scope, generation) != (pending.scope, pending.generation)
                or not _serial(pending.serial)
                or pending.serial >= MAX_SERIAL
                or pending.source_lane not in LANES
                or pending.target_lane not in LANES
                or not _serial(pending.source_generation)
                or not _serial(pending.target_generation)
                or not pending.target_generation
                or not _time(pending.created)
                or not _time(pending.expires)
                or pending.expires - pending.created != REVIEW_SECONDS
            ):
                return unavailable
            with session.store.db(timeout=0.05) as db:
                db.execute("BEGIN IMMEDIATE")
                now = session.store.clock()
                if not pending.created <= now < pending.expires or not _eligible(
                    session, scope, generation, db, now
                ):
                    return unavailable
                state = _state(db, session.account_id)
                if (
                    state["serial"],
                    state["lane"],
                    state["lane_generation"],
                    state["generations"].get(pending.target_lane, 1),
                ) != (
                    pending.serial,
                    pending.source_lane,
                    pending.source_generation,
                    pending.target_generation,
                ):
                    return unavailable
                chosen = _advance(
                    db,
                    session.account_id,
                    pending.serial,
                    session.epoch,
                    now,
                    operation="switch",
                    target=pending.target_lane,
                )
            session._repeat_source = None
            session._repeat_candidate = None
            return {
                "status": "switched",
                "switched_at": utc(now),
                "view": _view(chosen, epoch=session.epoch, offline=session.owner_offline),
                "previous_dialogue_retained": True,
                "saved_facts_retained": True,
                "work_unchanged": True,
            }
    except ERRORS + (AttributeError,):
        return unavailable


def _mark_studio_dialogue(db, session, candidate):
    """Called only inside the exact full ordinary Studio ACK transaction.

    No caller/client bool can create provenance; actual RepeatSource candidate
    must still match the current original journal and fully presented state.
    Offline and carrier playback are intentionally not cross-serial markers.
    """
    if (
        not db.in_transaction
        or type(candidate) is not RepeatSource
        or session._repeat_candidate is not candidate
        or session.owner_offline
        or session.crew_profile
        or session._carrier_live is not None
        or session._transport_live is None
    ):
        return False
    account = session.account_id
    state = _state(db, account)
    if (
        not state["admitted"]
        or state["epoch"] != session.epoch
        or event_serial(db, account, candidate.event_id) != state["serial"]
        or session.event_id != candidate.event_id
        or session.generation != candidate.generation
    ):
        return False
    exact = candidate.exact_text(db, account, session.id)
    if exact is None:
        return False
    row = db.execute(
        "SELECT u.id AS owner_id,u.content AS owner_text,a.id AS assistant_id,t.state,s.epoch "
        "FROM local_voice_turns t JOIN local_voice_sessions s ON s.id=t.session_id AND s.account_id=t.account_id "
        "JOIN studio_session_origins o ON o.session_id=s.id AND o.mode='normal' "
        "JOIN messages u ON u.account_id=t.account_id AND u.event_id=t.event_id AND u.role='user' AND u.journal_reply=0 "
        "JOIN messages a ON a.account_id=t.account_id AND a.event_id=t.event_id AND a.role='assistant' AND a.journal_reply=0 "
        "WHERE t.account_id=? AND t.event_id=? AND t.session_id=? AND t.action_id IS NULL "
        "AND NOT EXISTS(SELECT 1 FROM owner_action_links l WHERE l.account_id=t.account_id AND l.event_id=t.event_id) "
        "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=t.account_id AND p.item_id=t.event_id)",
        (account, candidate.event_id, session.id),
    ).fetchone()
    if (
        row is None
        or row["epoch"] != session.epoch
        or row["state"] not in {"displayed", "played"}
        or not ordinary_dialogue(row["owner_text"], exact, None)
        or session._active_session(db, require_transport=False) is None
    ):
        return False
    # No raw content copy. The exact original row identities are bound to
    # positive presentation/ordinary evidence while the same ACK commits.
    if (
        db.execute(
            "INSERT OR IGNORE INTO normal_conversation_lane_dialogue VALUES(?,?,?,?,?,?,?,?,?)",
            (
                account,
                candidate.event_id,
                state["serial"],
                session.epoch,
                session.id,
                row["owner_id"],
                row["assistant_id"],
                row["state"],
                session.store.clock(),
            ),
        ).rowcount
        != 1
    ):
        return False
    return True


def mark_studio_dialogue(db, session, candidate):
    # Failure to admit cross-lane recall must never make a genuinely completed
    # local presentation fail. The existing ordinary journal remains intact.
    try:
        return _mark_studio_dialogue(db, session, candidate)
    except ERRORS + (AttributeError,):
        return False


# Use this exact predicate *before* ORDER BY/LIMIT in Store.history; m is the
# existing messages alias. Same-current serial preserves all existing guards.
# Prior-serial rows need positive exact normal Studio ordinary-display marker;
# carrier, Offline, partial, status and work turns cannot enter this branch.
FOCUS_PREDICATE = (
    "AND (?=0 OR EXISTS(SELECT 1 FROM normal_conversation_focus_turns f JOIN normal_turns n "
    "ON n.account_id=f.account_id AND n.event_id=f.event_id WHERE f.account_id=m.account_id "
    "AND f.event_id=m.event_id AND f.serial=?)) "
)
HISTORY_PREDICATE = (
    "AND (?=0 OR EXISTS(SELECT 1 FROM normal_conversation_focus_turns f JOIN normal_turns n "
    "ON n.account_id=f.account_id AND n.event_id=f.event_id WHERE f.account_id=m.account_id AND f.event_id=m.event_id "
    "AND (f.serial=? OR (? IS NOT NULL AND EXISTS(SELECT 1 FROM normal_conversation_lane_serials ls "
    "JOIN normal_conversation_lane_dialogue d ON d.account_id=ls.account_id AND d.serial=ls.serial "
    "JOIN local_voice_turns t ON t.account_id=d.account_id AND t.event_id=d.event_id AND t.session_id=d.session_id "
    "JOIN local_voice_sessions s ON s.id=d.session_id AND s.account_id=d.account_id AND s.epoch=d.epoch "
    "JOIN studio_session_origins o ON o.session_id=s.id AND o.mode='normal' "
    "JOIN accounts a ON a.id=d.account_id AND a.epoch=d.epoch "
    "JOIN messages u ON u.id=d.owner_message_id AND u.account_id=d.account_id AND u.event_id=d.event_id AND u.role='user' AND u.journal_reply=0 "
    "JOIN messages r ON r.id=d.assistant_message_id AND r.account_id=d.account_id AND r.event_id=d.event_id AND r.role='assistant' AND r.journal_reply=0 "
    "WHERE ls.account_id=f.account_id AND ls.serial=f.serial AND ls.lane=? AND ls.lane_generation=? AND ls.serial<? "
    "AND d.event_id=f.event_id AND d.epoch=ls.epoch AND t.state=d.presentation AND t.action_id IS NULL "
    "AND length(u.content)>0 AND length(r.content)>0 AND ((t.state='displayed' AND t.heard=0) OR (t.state='played' AND t.heard=length(r.content))) "
    "AND ((m.role='user' AND m.id=d.owner_message_id) OR (m.role='assistant' AND m.id=d.assistant_message_id)) "
    "AND m.journal_reply=0 "
    "AND NOT EXISTS(SELECT 1 FROM owner_action_links l WHERE l.account_id=d.account_id AND l.event_id=d.event_id) "
    "AND NOT EXISTS(SELECT 1 FROM company_turns c2 WHERE c2.account_id=d.account_id AND c2.event_id=d.event_id) "
    "AND NOT EXISTS(SELECT 1 FROM privacy_items p2 WHERE p2.account_id=d.account_id AND p2.item_id=d.event_id)"
    "))))) "
)


def history_parameters(db, owner, current_event, *, for_reasoning=True, normal=True, allow_lane_recall=True):
    """Six exact parameters for HISTORY_PREDICATE; fail closed on invalid lane.

    The existing non-reasoning and Company contexts keep their prior filters.
    Offline must retain its existing same-session SQL and set no lane recall.
    """
    if not for_reasoning or not normal:
        return (0, 0, None, None, None, None)
    denied = (None, None, None, None, None, None)
    try:
        serial = reasoning_serial(db, owner, current_event)
        if serial is None:
            return denied
        if (
            serial
            and db.execute(
                "SELECT 1 FROM messages m JOIN normal_turns n ON n.account_id=m.account_id AND n.event_id=m.event_id "
                "WHERE m.account_id=? AND m.event_id=? AND m.role='user' "
                "AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id) "
                "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=m.account_id AND p.item_id=m.event_id)",
                (owner, current_event),
            ).fetchone()
            is None
        ):
            return denied
        state = _state(db, owner)
        if not state["admitted"]:
            return (serial, serial, None, None, None, None)
        account = db.execute("SELECT epoch FROM accounts WHERE id=? AND enabled=1", (owner,)).fetchone()
        if (
            serial != state["serial"]
            or account is None
            or account["epoch"] != state["epoch"]
            or event_serial(db, owner, current_event) != serial
        ):
            return denied
        if not allow_lane_recall:
            return (serial, serial, None, None, None, None)
        return (serial, serial, state["lane"], state["lane"], state["lane_generation"], serial)
    except ERRORS + (AttributeError,):
        return denied


def history_clause(db, owner, current_event, *, for_reasoning=True, normal=True, allow_lane_recall=True):
    """Return one of two constant SQL predicates and its exact parameters.

    A carrier-only Store may not yet contain the local Studio tables; SQLite
    resolves table names even in an inactive OR branch. Never parse the lane
    branch without a live admitted lane and its required schema.
    """
    params = history_parameters(
        db,
        owner,
        current_event,
        for_reasoning=for_reasoning,
        normal=normal,
        allow_lane_recall=allow_lane_recall,
    )
    if params[2] is not None:
        present = db.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('local_voice_turns','local_voice_sessions','studio_session_origins','normal_conversation_lane_dialogue')"
        ).fetchone()[0]
        if present == 4:
            return HISTORY_PREDICATE, params
    return FOCUS_PREDICATE, params[:2]

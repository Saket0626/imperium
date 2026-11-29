"""Owner-confirmed local contacts. A contact supplies identity, never permission."""

from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
import hashlib
import json
import math
import re
import secrets
import unicodedata

from .contracts import ProviderError
from .policy import (
    MAIL_ALIAS,
    mentioned_addresses,
    named_mail_recipient,
    owner_mail_alias,
    owner_mail_literals,
    retarget_named_mail,
    unquoted_instructions,
)
from .profiles import render_event
from .provider_time import parse_provider_time
from .store import Store, bandwidth_sms_parts, encode, identity, utc


CONFIRMATION_NEEDED = "mail-contact-needs-confirmation"
CONFIRMATION_REPLY = "I couldn't confirm the recipient against your saved contact. Please check the address and repeat the request."
ANSWER_UNAVAILABLE = "mail-recipient-answer-unavailable"
ANSWER_REPLY = "I couldn't match that answer to the current recipient question. Please repeat the email request with the full name or exact address."
HANDOFF_WAIT_REPLY = "The recipient question was still on its way. Please reply after it arrives."
_QUESTION_SECONDS = 900
_VOICE_QUESTION = "voice-mail-recipient-question"
_ANSWER_INTRO = re.compile(r"^(?:please\s+use|use|i\s+mean|i\s+meant)\s+", re.IGNORECASE)
_ANSWER_POLITE_END = re.compile(r",?\s+please$", re.IGNORECASE)


class RecipientAmbiguity(ProviderError):
    def __init__(self, name, choices=(), revisions=None):
        super().__init__("mail-recipient-ambiguous")
        self.name, self.choices = name, choices
        self.revisions = revisions or {}

    def presentation(self):
        return {"mail_recipient_question": {"name": self.name, "choices": self.revisions}}

    def question(self, preferences, *, channel="sms", handoff=False):
        if self.choices:
            reply = render_event(
                "mail_recipient_choices", " or ".join(self.choices) + "?", preferences, channel
            )
        else:
            reply = render_event("mail_recipient_address", self.name + "?", preferences, channel)
        if handoff:
            reply += ' Say "text me instead" to answer by text, or repeat the email request with the full name or address.'
        return reply


def _alias(alias):
    name = unicodedata.normalize("NFKC", alias.strip()).replace("’", "'")
    if not 1 <= len(name) <= 80 or not re.fullmatch(MAIL_ALIAS, name):
        raise ValueError("invalid-contact-alias")
    return name.casefold(), name


def save(store, account_id, alias, address, *, hours=None):
    from .google import GoogleConnector

    key, name = _alias(alias)
    address = GoogleConnector._address(address)
    if hours is not None and (not math.isfinite(hours) or not 0 < hours <= 87600):
        raise ValueError("invalid-contact-expiry")
    store.account(account_id)
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        now = store.clock()
        expires = now + hours * 3600 if hours is not None else None
        db.execute(
            "INSERT INTO mail_contacts VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(account_id,alias_key) DO UPDATE SET name=excluded.name,address=excluded.address,"
            "revision=excluded.revision,confirmed=excluded.confirmed,expires=excluded.expires",
            (account_id, key, name, address, secrets.token_hex(16), now, expires),
        )


def remove(store, account_id, alias):
    key, _ = _alias(alias)
    store.account(account_id)
    with store.db() as db:
        db.execute("PRAGMA secure_delete=ON")
        return bool(
            db.execute(
                "DELETE FROM mail_contacts WHERE account_id=? AND alias_key=?", (account_id, key)
            ).rowcount
        )


def inspect(store, account_id):
    store.account(account_id)
    with store.db() as db:
        return [
            {
                "alias": row["name"],
                "address": row["address"],
                "source": "owner-confirmed-local",
                "confirmed_at": utc(row["confirmed"]),
                "expires_at": utc(row["expires"]) if row["expires"] is not None else None,
            }
            for row in db.execute(
                "SELECT name,address,confirmed,expires FROM mail_contacts WHERE account_id=? ORDER BY alias_key",
                (account_id,),
            )
        ]


def _resolve(db, account_id, text, now):
    alias = owner_mail_alias(unicodedata.normalize("NFKC", text))
    if alias is None or len(alias) > 80:
        return None
    try:
        key, _ = _alias(alias)
    except ValueError:
        return None
    return db.execute(
        "SELECT alias_key,name,address,revision FROM mail_contacts "
        "WHERE account_id=? AND alias_key=? AND (expires IS NULL OR expires>?)",
        (account_id, key, now),
    ).fetchone()


def for_turn(store, account_id, text, *, allow_short=False):
    with store.db() as db:
        now = store.clock()
        row = _resolve(db, account_id, text, now)
        if row is not None:
            return dict(row)
        if allow_short and (name := _requested_name(text)):
            match = _match_name(db, account_id, name, now)
            if isinstance(match, RecipientAmbiguity):
                raise match
            if match is None and set(owner_mail_literals(text)) == {"subject", "body"}:
                raise RecipientAmbiguity(name)
            if match and not mentioned_addresses(unquoted_instructions(text)):
                return match
        return None


def ambiguity(store, account_id, text):
    name = _requested_name(text)
    if name is None:
        return None
    with store.db() as db:
        match = _match_name(db, account_id, name, store.clock())
        return match if isinstance(match, RecipientAmbiguity) else None


def _requested_name(text):
    name = named_mail_recipient(unicodedata.normalize("NFKC", text))
    return name if name and len(name) <= 80 else None


def destination_clarification(operation, text, preferences, *, channel="sms", handoff=False):
    if operation == "gmail.send" and (name := _requested_name(text)):
        question = RecipientAmbiguity(name)
        return question.question(preferences, channel=channel, handoff=handoff), question.presentation()
    return "Please repeat the email request with one exact email address.", {}


def _match_name(db, account_id, name, now):
    key, name = _alias(name)
    prefix, suffix = key + " ", " " + key
    confirmed = db.execute(
        "SELECT min(alias_key) AS alias_key,address FROM mail_contacts WHERE account_id=? "
        "AND (expires IS NULL OR expires>?) AND (alias_key=? OR (alias_key>=? AND alias_key<?) "
        "OR substr(alias_key, ?)=?) "
        "GROUP BY address ORDER BY min(alias_key) LIMIT 3",
        (account_id, now, key, prefix, key + "!", -len(suffix), suffix),
    ).fetchall()
    if len(confirmed) > 1:
        if len(confirmed) != 2:
            return RecipientAmbiguity(name)
        rows = db.execute(
            "SELECT alias_key,name,revision FROM mail_contacts WHERE account_id=? AND alias_key IN (?,?) "
            "ORDER BY alias_key",
            (account_id, confirmed[0]["alias_key"], confirmed[1]["alias_key"]),
        ).fetchall()
        return RecipientAmbiguity(
            name, tuple(row["name"] for row in rows), {row["alias_key"]: row["revision"] for row in rows}
        )
    addresses = {row["address"] for row in confirmed}
    # A bounded name/address note can reveal uncertainty. It can neither
    # populate verified choices nor select a destination for a send.
    for (content,) in db.execute(
        "SELECT content FROM memories WHERE account_id=? ORDER BY updated DESC LIMIT 50", (account_id,)
    ):
        for entry in re.split(r"[;\n]", content):
            label, _, address = entry.partition(":")
            address = address.strip()
            try:
                label_key, _ = _alias(label)
            except ValueError:
                continue
            if (label_key == key or label_key.startswith(prefix) or label_key.endswith(suffix)) and (
                mentioned_addresses(address) == [address]
            ):
                addresses.add(address)
                if len(addresses) > 1:
                    return RecipientAmbiguity(name)
    if not confirmed:
        return None
    row = db.execute(
        "SELECT alias_key,name,address,revision FROM mail_contacts WHERE account_id=? AND alias_key=? "
        "AND address=? AND (expires IS NULL OR expires>?)",
        (account_id, confirmed[0]["alias_key"], confirmed[0]["address"], now),
    ).fetchone()
    return {**dict(row), "short_name": True} if row is not None else None


def short_contact(contact):
    return bool(contact and contact.get("short_name") is True)


def exact_short_draft(contact, text):
    if not short_contact(contact):
        return None
    literals = owner_mail_literals(text)
    if set(literals) == {"subject", "body"}:
        return {"name": "gmail.send", "arguments": {**literals, "to": contact["address"]}}
    return None


def bind_short_draft(contact, action):
    if not short_contact(contact) or action is None:
        return action
    if action["name"] != "gmail.send":
        raise ProviderError(CONFIRMATION_NEEDED)
    return {**action, "arguments": {**action["arguments"], "to": contact["address"]}}


@dataclass(frozen=True)
class RecipientAnswer:
    question_event: str
    answer_event: str
    original_request: str
    address: str
    contact: dict[str, str]
    question_binding: str | None
    handoff_sources: tuple[str, ...] = ()

    def digest(self, *, spoken=False):
        fields = asdict(self)
        if not spoken:
            # Existing text reservations already bind their route in the conversation task.
            fields.pop("question_binding")
        if not self.handoff_sources:
            fields.pop("handoff_sources")
        return hashlib.sha256(encode(fields).encode()).hexdigest()

    def literals(self):
        return {**owner_mail_literals(self.original_request), "to": self.address}

    def exact_action(self):
        literals = self.literals()
        return (
            {"name": "gmail.send", "arguments": literals}
            if set(literals) == {"to", "subject", "body"}
            else None
        )

    def scope_reasoning(self, history, context):
        capabilities = context["capabilities"]
        if "gmail.send" not in capabilities:
            raise ProviderError(ANSWER_UNAVAILABLE)
        history[-1] = {
            **history[-1],
            "content": retarget_named_mail(self.original_request, self.address),
        }
        context.setdefault("catalog_capabilities", capabilities)
        context["capabilities"] = {"gmail.send": capabilities["gmail.send"]}
        context.pop("calendar_reference", None)

    def check_action(self, action):
        if action["name"] != "gmail.send" or action["arguments"].get("to") != self.address:
            raise ProviderError(ANSWER_UNAVAILABLE)
        return {**action, "arguments": {**action["arguments"], **self.literals()}}


@dataclass(frozen=True)
class RecipientReadback:
    original_event: str
    original_digest: str
    name: str
    choices: dict[str, str]
    aliases: tuple[str, ...]
    question_binding: str | None
    handoff_sources: tuple[str, ...] = ()

    def digest(self, *, spoken=False):
        fields = asdict(self)
        if not self.handoff_sources:
            fields.pop("handoff_sources")
        return hashlib.sha256(encode({"readback": fields, "spoken": spoken}).encode()).hexdigest()

    def presentation(self):
        return {
            "mail_recipient_question": {
                "name": self.name,
                "choices": self.choices,
                "original_event": self.original_event,
                "original_digest": self.original_digest,
                "original_binding": self.question_binding,
                **({"handoff_sources": self.handoff_sources} if self.handoff_sources else {}),
            }
        }

    def question(self, preferences, *, channel="sms", handoff=False):
        again = render_event("mail_recipient_repeat", preferences=preferences, channel=channel)
        return again + RecipientAmbiguity(self.name, self.aliases).question(
            preferences, channel=channel, handoff=handoff
        )


def _needs_readback(key, cue, options):
    if key is None or len(key.split()) > 4:
        return False
    if cue or key in {"yes", options["name"].casefold()}:
        return True
    # Similarity only triggers a question about the already displayed options.
    return any(SequenceMatcher(None, key, alias).ratio() >= 0.74 for alias in options["choices"])


def _readback(db, account_id, original, options, question_binding, now, *, handoff_sources=()):
    choices = options["choices"]
    aliases = []
    for alias, revision in choices.items():
        current = db.execute(
            "SELECT name FROM mail_contacts WHERE account_id=? AND alias_key=? AND revision=? "
            "AND (expires IS NULL OR expires>?)",
            (account_id, alias, revision, now),
        ).fetchone()
        if current is None:
            raise ProviderError(ANSWER_UNAVAILABLE)
        aliases.append(current["name"])
    return RecipientReadback(
        original["event_id"],
        hashlib.sha256(original["content"].encode()).hexdigest(),
        options["name"],
        choices,
        tuple(aliases),
        question_binding,
        handoff_sources,
    )


def record_voice_question(db, account, event_id, question, reply, now):
    detail = {
        "options": question,
        "epoch": account["epoch"],
        "digest": hashlib.sha256(reply.encode()).hexdigest(),
    }
    db.execute(
        "INSERT INTO activity(account_id,task_id,event,detail,created) VALUES(?,?,?,?,?)",
        (account["id"], event_id, _VOICE_QUESTION, encode(detail), now),
    )


def mark_voice_question_played(db, account_id, event_id, now):
    db.execute(
        "UPDATE activity SET detail=json_set(detail,'$.played_at',?) WHERE account_id=? AND task_id=? AND event=?",
        (now, account_id, event_id, _VOICE_QUESTION),
    )


def _voice_question(db, account_id, event_id):
    row = db.execute(
        "SELECT detail FROM activity WHERE account_id=? AND task_id=? AND event=? ORDER BY id DESC LIMIT 1",
        (account_id, event_id, _VOICE_QUESTION),
    ).fetchone()
    return json.loads(row["detail"]) if row else None


def mail_handoff_event(db, account_id, event_id):
    from .calendar_plan import _prior_owner_turn, source_turn
    from .studio_conversation_focus import same_focus

    source = source_turn(db, account_id, event_id)
    previous = _prior_owner_turn(db, account_id, source) if source else None
    if previous is None:
        return None
    prior = Store.mail_handoff_task(db, account_id, previous["event_id"])
    if prior is not None:
        question_event = json.loads(prior["mail_handoff"])["event_id"]
        if not same_focus(db, account_id, event_id, prior["id"]):
            return None
    else:
        question_event = previous["event_id"]
    asked = _voice_question(db, account_id, question_event)
    if asked is None or not same_focus(db, account_id, event_id, question_event):
        return None
    options = asked["options"]
    sources = (*options.get("handoff_sources", ()), options.get("original_event") or question_event)
    return question_event if all(same_focus(db, account_id, event_id, source) for source in sources) else None


def _mail_handoff_source(db, account_id, event_id, now):
    from .calendar_plan import source_turn
    from .presence import current_db

    asked = _voice_question(db, account_id, event_id)
    question = source_turn(db, account_id, event_id)
    epoch = db.execute(
        "SELECT a.epoch FROM accounts a LEFT JOIN google_connection_changes g ON g.account_id=a.id "
        "WHERE a.id=? AND a.enabled=1 AND g.account_id IS NULL",
        (account_id,),
    ).fetchone()
    if (
        asked is None
        or question is None
        or epoch is None
        or asked["epoch"] != epoch[0]
        or not current_db(db, account_id, event_id)
    ):
        return None
    options = asked["options"]
    if any(not current_db(db, account_id, event) for event in options.get("handoff_sources", ())):
        return None
    original = question
    if original_event := options.get("original_event"):
        original = source_turn(db, account_id, original_event)
        if (
            original is None
            or original["id"] >= question["id"]
            or hashlib.sha256(original["content"].encode()).hexdigest() != options.get("original_digest")
            or not current_db(db, account_id, original_event)
        ):
            return None
    deadline = original["created"] + _QUESTION_SECONDS
    if not original["created"] <= question["created"] <= now < deadline:
        return None
    try:
        original_question = _readback(db, account_id, original, options, options.get("original_binding"), now)
    except ProviderError:
        return None
    return original, options, original_question, deadline


def mail_handoff_draft(db, account_id, event_id, preferences, now, binding):
    source = _mail_handoff_source(db, account_id, event_id, now)
    if source is None:
        return None
    _, options, question, deadline = source
    if question.question_binding is not None and question.question_binding != binding:
        return None
    reply = RecipientAmbiguity(question.name, question.aliases).question(preferences)
    use_aliases = bool(question.aliases)
    if binding is None and bandwidth_sms_parts(reply) != [reply]:
        reply = render_event("mail_recipient_handoff_address", preferences=preferences)
        use_aliases = False
    proof = {
        "event_id": event_id,
        "source_digest": question.original_digest,
        "options_digest": hashlib.sha256(encode(options).encode()).hexdigest(),
        "reply_digest": hashlib.sha256(reply.encode()).hexdigest(),
        "use_aliases": use_aliases,
    }
    return proof, reply, deadline


def mail_handoff_current(db, account_id, proof, reply, now):
    source = _mail_handoff_source(db, account_id, proof["event_id"], now)
    return bool(
        source
        and type(reply) is str
        and proof["source_digest"] == source[2].original_digest
        and proof["options_digest"] == hashlib.sha256(encode(source[1]).encode()).hexdigest()
        and proof["reply_digest"] == hashlib.sha256(reply.encode()).hexdigest()
    )


class MailHandoffBeforeDelivery(ProviderError):
    def __init__(self, event, task_id, expires):
        super().__init__("mail-recipient-handoff-awaiting-delivery")
        self.proof = {"event": event, "task_id": task_id, "expires": expires}


def _preceding_mail_handoff(db, account_id, previous):
    event = previous["event_id"]
    handoff = Store.mail_handoff_task(db, account_id, event)
    if handoff is not None:
        return event, handoff
    prior = db.execute(
        "SELECT json_extract(t.result,'$.presentation.mail_recipient_retry') AS proof FROM tasks t "
        "JOIN accounts a ON a.id=t.account_id AND a.epoch=t.epoch WHERE t.account_id=? AND t.id=? "
        "AND t.kind='conversation' AND t.state='verified' "
        "AND json_type(t.result,'$.presentation.mail_recipient_retry')='object'",
        (account_id, identity(account_id, "conversation", event)),
    ).fetchone()
    if prior:
        from .presence import current_db

        proof = json.loads(prior["proof"])
        handoff = Store.mail_handoff_task(db, account_id, proof["event"])
        if handoff and handoff["id"] == proof["task_id"] and current_db(db, account_id, event):
            return proof["event"], handoff
    return None, None


def _voice_question_played(db, account_id, question_event, answer_event, proof, answer_at, *, spoken):
    played_at = proof.get("played_at")
    if type(played_at) not in (float, int) or played_at > answer_at:
        return False
    played = db.execute(
        "SELECT v.session_id,m.content FROM local_voice_turns v JOIN messages m "
        "ON m.account_id=v.account_id AND m.event_id=v.event_id AND m.role='assistant' "
        "WHERE v.account_id=? AND v.event_id=? AND v.state='played'",
        (account_id, question_event),
    ).fetchone()
    if not played or hashlib.sha256(played["content"].encode()).hexdigest() != proof["digest"]:
        return False
    if not spoken:
        return True
    return (
        db.execute(
            "SELECT 1 FROM local_voice_turns WHERE account_id=? AND event_id=? AND session_id=?",
            (account_id, answer_event, played["session_id"]),
        ).fetchone()
        is not None
    )


def _delivered_question(db, account_id, question, reply, answer_at, epoch, provider, binding):
    from .presence import current_db

    bodies = bandwidth_sms_parts(reply) if provider == "bandwidth" and binding is None else [reply]
    key = question + ":reply:0"
    for index, body in enumerate(bodies):
        part_id = (
            identity(account_id, "sms", key, "part", index) if index else identity(account_id, "sms", key)
        )
        row = db.execute(
            "SELECT json_extract(result,'$.retrieved_at') AS at FROM tasks WHERE id=? AND account_id=? "
            "AND epoch=? AND parent=? AND kind='sms' AND state='delivered' "
            "AND json_extract(result,'$.delivery')='delivered' AND json_extract(args,'$.body')=? "
            "AND json_extract(args,'$.messages_binding') IS ?",
            (part_id, account_id, epoch, question, body, binding),
        ).fetchone()
        received = parse_provider_time(row["at"]) if row else None
        if received is None or received > answer_at or not current_db(db, account_id, part_id):
            return False
    return True


def _answer(db, account, event_id, text, binding, now, *, spoken=False):
    from .calendar_plan import _prior_owner_turn, source_turn
    from .presence import current_db
    from .studio_conversation_focus import same_focus

    text = text.strip().rstrip(".!?").rstrip()
    text, cue = _ANSWER_INTRO.subn("", text, count=1)
    text = _ANSWER_POLITE_END.sub("", text).rstrip()
    address = text if len(text) <= 254 and mentioned_addresses(text) == [text] else None
    try:
        key, _ = _alias(text)
    except ValueError:
        if address is None:
            return None
        key = None
    account_id = account["id"]
    source = source_turn(db, account_id, event_id)
    previous = _prior_owner_turn(db, account_id, source) if source else None
    if previous is None:
        return None
    prior_at = previous["created"]
    handoff_event, handoff = _preceding_mail_handoff(db, account_id, previous)
    question = identity(account_id, "conversation", previous["event_id"])
    row = db.execute(
        "SELECT result,epoch,json_extract(args,'$.messages_binding') AS binding FROM tasks "
        "WHERE account_id=? AND id=? AND kind='conversation' AND state='verified' "
        "AND json_type(result,'$.presentation.mail_recipient_question')='object'",
        (account_id, question),
    ).fetchone()
    voice = None
    if handoff is not None:
        proof = json.loads(handoff["mail_handoff"])
        if not all(
            same_focus(db, account_id, event_id, source_event)
            for source_event in (handoff_event, handoff["id"], proof["event_id"])
        ):
            raise ProviderError(ANSWER_UNAVAILABLE)
        asked = _voice_question(db, account_id, proof["event_id"])
        if asked is None:
            raise ProviderError(ANSWER_UNAVAILABLE)
        options, epoch, question_binding = asked["options"], asked["epoch"], handoff["binding"]
    elif row is None:
        voice = _voice_question(db, account_id, previous["event_id"])
        if voice is None:
            return None
        options, epoch, question_binding = voice["options"], voice["epoch"], None
    else:
        if not same_focus(db, account_id, event_id, question):
            raise ProviderError(ANSWER_UNAVAILABLE)
        result = json.loads(row["result"])
        options, epoch, question_binding = (
            result["presentation"]["mail_recipient_question"],
            row["epoch"],
            row["binding"],
        )
    choice = options["choices"].get(key)
    repeat = address is None and choice is None and _needs_readback(key, cue, options)
    if address is None and choice is None and not repeat:
        return None
    if handoff is not None:
        if not handoff["current"] or not mail_handoff_current(db, account_id, proof, handoff["body"], now):
            raise ProviderError(ANSWER_UNAVAILABLE)
        previous = source_turn(db, account_id, proof["event_id"])
        if previous is None:
            raise ProviderError(ANSWER_UNAVAILABLE)
        if not proof["use_aliases"]:
            repeat, choice, options = address is None, None, {**options, "choices": {}}
    original = previous
    original_binding = question_binding
    if original_event := options.get("original_event"):
        original = source_turn(db, account_id, original_event)
        if (
            original is None
            or original["id"] >= previous["id"]
            or hashlib.sha256(original["content"].encode()).hexdigest() != options.get("original_digest")
            or not current_db(db, account_id, original_event)
            or not same_focus(db, account_id, event_id, original_event)
        ):
            raise ProviderError(ANSWER_UNAVAILABLE)
        original_binding = question_binding if handoff is not None else options.get("original_binding")
    if (
        epoch != account["epoch"]
        or not prior_at <= source["created"]
        or not previous["created"] <= source["created"] <= now < original["created"] + _QUESTION_SECONDS
        or not current_db(db, account_id, previous["event_id"])
        or not current_db(db, account_id, event_id)
        or (not spoken and source["provider_time"] is None)
    ):
        raise ProviderError(ANSWER_UNAVAILABLE)
    provider_time = source["provider_time"]
    answer_at = source["created"] if provider_time is None else min(source["created"], provider_time)
    handoff_sources = tuple(options.get("handoff_sources", ()))
    if any(
        not current_db(db, account_id, event) or not same_focus(db, account_id, event_id, event)
        for event in handoff_sources
    ):
        raise ProviderError(ANSWER_UNAVAILABLE)
    if handoff is not None:
        if (
            spoken
            or binding != question_binding
            or not current_db(db, account_id, handoff_event)
            or not current_db(db, account_id, handoff["id"])
        ):
            raise ProviderError(ANSWER_UNAVAILABLE)
        retrieved = parse_provider_time(handoff["retrieved"])
        observed = handoff["state"] == "delivered" and retrieved is not None and retrieved <= answer_at
        if not observed and handoff["state"] in {"waiting", "running", "submitted", "uncertain", "delivered"}:
            raise MailHandoffBeforeDelivery(
                handoff_event, handoff["id"], original["created"] + _QUESTION_SECONDS
            )
        handoff_sources += (previous["event_id"], handoff_event, handoff["id"])
    elif voice is not None:
        observed = _voice_question_played(
            db, account_id, previous["event_id"], event_id, voice, answer_at, spoken=spoken
        )
    else:
        observed = (spoken or binding == question_binding) and _delivered_question(
            db,
            account_id,
            question,
            result["reply"],
            answer_at,
            epoch,
            account["sms_provider"],
            question_binding,
        )
    if not observed:
        raise ProviderError(ANSWER_UNAVAILABLE)
    if repeat:
        return _readback(
            db, account_id, original, options, original_binding, now, handoff_sources=handoff_sources
        )
    contact = {}
    if choice is not None:
        saved = db.execute(
            "SELECT address FROM mail_contacts WHERE account_id=? AND alias_key=? AND revision=? "
            "AND (expires IS NULL OR expires>?)",
            (account_id, key, choice, now),
        ).fetchone()
        if saved is None:
            raise ProviderError(ANSWER_UNAVAILABLE)
        address, contact = saved["address"], {"alias_key": key, "revision": choice}
    if address is None or retarget_named_mail(original["content"], address) is None:
        raise ProviderError(ANSWER_UNAVAILABLE)
    return RecipientAnswer(
        original["event_id"],
        event_id,
        original["content"],
        address,
        contact,
        original_binding,
        handoff_sources,
    )


def capture_answer(db, account, event_id, text, binding, now, *, spoken=False):
    try:
        value = _answer(db, account, event_id, text, binding, now, spoken=spoken)
    except MailHandoffBeforeDelivery as error:
        return {"mail_recipient_answer": ANSWER_UNAVAILABLE, "mail_recipient_retry": error.proof}
    except ProviderError:
        return {"mail_recipient_answer": ANSWER_UNAVAILABLE}
    return {"mail_recipient_answer": value.digest(spoken=spoken)} if value else {}


def capture_voice_answer(db, account_id, event_id, text, now):
    account = db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if account is None or account["sms_provider"] == "local":
        return {}
    return capture_answer(db, account, event_id, text, None, now, spoken=True)


def read_answer(db, account, task_args, now, *, spoken=False):
    expected = task_args["mail_recipient_answer"]
    if expected == ANSWER_UNAVAILABLE:
        raise ProviderError(ANSWER_UNAVAILABLE)
    answer = _answer(
        db,
        account,
        task_args["event_id"],
        task_args["text"],
        task_args.get("messages_binding"),
        now,
        spoken=spoken,
    )
    if answer is None or answer.digest(spoken=spoken) != expected:
        raise ProviderError(ANSWER_UNAVAILABLE)
    return answer


def bind_answer(db, account_id, task_args, name, arguments, now, *, spoken=False):
    account = db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    answer = read_answer(db, account, task_args, now, spoken=spoken)
    if (
        not isinstance(answer, RecipientAnswer)
        or name != "gmail.send"
        or any(arguments.get(field) != val for field, val in answer.literals().items())
    ):
        raise ProviderError(ANSWER_UNAVAILABLE)
    return {
        "mail_answer_source": [answer.question_event, answer.answer_event],
        **({"mail_handoff_sources": answer.handoff_sources} if answer.handoff_sources else {}),
        **({"mail_contact": answer.contact} if answer.contact else {}),
    }


def context(contact):
    return {
        "name": contact["name"],
        "content": "Owner-confirmed email address: " + contact["address"],
        "source": "owner-confirmed-local-contact",
    }


def bind(db, account_id, event_id, operation, arguments, contact, now, *, revision_id=None):
    """Freeze the observed contact revision into the action before queueing."""
    if operation != "gmail.send":
        return {}
    source = db.execute(
        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (account_id, event_id),
    ).fetchone()
    if contact is None:
        if revision_id is None:
            if source is not None and (name := _requested_name(source[0])):
                match = _match_name(db, account_id, name, now)
                if isinstance(match, RecipientAmbiguity):
                    raise match
                if match is None:
                    raise RecipientAmbiguity(name)
                raise ProviderError(CONFIRMATION_NEEDED)
            return {}
        target = db.execute(
            "SELECT t.args FROM action_revisions r JOIN tasks t ON t.id=r.target_id AND t.account_id=r.account_id "
            "WHERE r.account_id=? AND r.id=? AND t.kind='action'",
            (account_id, revision_id),
        ).fetchone()
        previous = json.loads(target[0]) if target is not None else {}
        if (
            "mail_contact" not in previous
            or previous.get("name") != operation
            or previous["arguments"].get("to") != arguments.get("to")
        ):
            return {}
        if not current(db, account_id, previous, now):
            raise ProviderError(CONFIRMATION_NEEDED)
        return {"mail_contact": previous["mail_contact"]}
    if short_contact(contact):
        name = _requested_name(source[0]) if source is not None else None
        live = _match_name(db, account_id, name, now) if name is not None else None
        if isinstance(live, RecipientAmbiguity):
            raise live
    else:
        row = _resolve(db, account_id, source[0], now) if source is not None else None
        live = dict(row) if row is not None else None
    if live is None or live != contact or contact["address"] != arguments.get("to"):
        raise ProviderError(CONFIRMATION_NEEDED)
    keys = ("alias_key", "revision", "short_name") if short_contact(contact) else ("alias_key", "revision")
    return {"mail_contact": {key: contact[key] for key in keys}}


def current(db, account_id, args, now):
    from .presence import current_db

    if (events := args.get("mail_answer_source")) and db.execute(
        "SELECT COUNT(*) FROM messages WHERE account_id=? AND event_id IN (?,?) AND role='user'",
        (account_id, *events),
    ).fetchone()[0] != 2:
        return False
    if any(not current_db(db, account_id, event) for event in args.get("mail_handoff_sources", ())):
        return False
    if "mail_contact" not in args:
        return True
    binding = args["mail_contact"]
    return (
        db.execute(
            "SELECT 1 FROM mail_contacts WHERE account_id=? AND alias_key=? AND revision=? AND address=? "
            "AND (expires IS NULL OR expires>?)",
            (account_id, binding["alias_key"], binding["revision"], args["arguments"].get("to"), now),
        ).fetchone()
        is not None
    )

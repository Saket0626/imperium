"""Recalculate an exact result from the immediately preceding local Studio exchange."""

import re
from fractions import Fraction

from .quick_replies import (
    QuickReply,
    _SPOKEN_OPERAND,
    _WORD_NUMBER,
    _number,
    _spoken_operand,
    answer,
    gear_inputs,
    tip_inputs,
)


_COUNT = rf"(?P<count>{_WORD_NUMBER}|[1-9][0-9]?)"
_PARTY = re.compile(
    rf"(?:(?:and )?what if (?:there are|we have|it's) |(?:now |instead )?split (?:that|it) "
    rf"(?:between|among) |(?:how about|what about) ){_COUNT} (?:of us|people|ways)(?: instead| now)?"
)
_REVERSE = re.compile(
    r"(?:(?:and )?(?:what )?if (?:i|we) |(?:now |please )?)reverse (?:the )?sun(?: gear)?"
    r"(?: at the same speed)?"
)
_TIP_RATE = re.compile(
    rf"(?:(?:actually[, ]+)?(?:make|change) (?:the )?tip (?:to )?|what (?:about|if we tip) )"
    rf"(?P<rate>{_WORD_NUMBER}|(?:0|[1-9][0-9]{{0,2}})(?:\.[0-9]{{1,2}})?)\s*(?:%|percent)(?: tip| instead)?"
)
_SUN_RATE = re.compile(
    rf"(?:what if (?:the )?sun(?: gear)? (?:spins|turns) at |(?:set|change) (?:the )?sun speed to )"
    rf"(?P<rpm>{_SPOKEN_OPERAND}) (?:rpm|revolutions per minute)(?: instead)?"
)
_SCALE = re.compile(r"(?:now |then )?(double|triple|halve) (?:that|it|the result)")


def _text(value):
    return value.strip().casefold().replace("’", "'").rstrip(".!?").strip()


def _change(text):
    if not isinstance(text, str) or len(text) > 160 or not text.isprintable():
        return None
    normalized = _text(text)
    if count := _PARTY.fullmatch(normalized):
        people = int(_spoken_operand(count["count"]))
        if 2 <= people <= 99:
            return ("party", people)
    if _REVERSE.fullmatch(normalized):
        return ("reverse", None)
    if tip := _TIP_RATE.fullmatch(normalized):
        rate = _spoken_operand(tip["rate"])
        if rate <= 100:
            return ("tip", rate)
    if sun := _SUN_RATE.fullmatch(normalized):
        return ("sun", _spoken_operand(sun["rpm"]))
    if scale := _SCALE.fullmatch(normalized):
        return ("scale", {"double": 2, "triple": 3, "halve": Fraction(1, 2)}[scale[1]])
    return None


def _apply(source, previous, change, preferences, params):
    if change[0] == "scale" and previous.value is not None:
        factor = change[1]
        value = previous.value * factor
        return source, QuickReply(
            f"{_number(previous.value)} × {_number(factor)} = {_number(value)}.", "arithmetic", value=value
        )
    if change[0] in {"party", "tip"} and (bill := tip_inputs(source)):
        marker = "$" if bill["currency"] else ""
        rate = change[1] if change[0] == "tip" else _spoken_operand(bill["rate"])
        diners = change[1] if change[0] == "party" else bill["diners"]
        split = f", split {int(_spoken_operand(str(diners)))} ways" if diners else ""
        source = f"{_number(rate)}% tip on {marker}{_number(_spoken_operand(bill['bill']))}{split}"
    elif change[0] in {"reverse", "sun"} and (gear := gear_inputs(source)):
        rpm = change[1] if change[0] == "sun" else -_spoken_operand(gear["rpm"])
        source = f"a5 gear speeds at {_number(rpm)} sun rpm"
    else:
        return source, None
    return source, answer(source, preferences, **params)


def local_answer(store, account, event_id, text):
    change = _change(text)
    if not change or not event_id.startswith("local-voice:"):
        return None
    from .presence import current_db
    from .studio_conversation_focus import same_focus

    now, owner = store.clock(), account["id"]
    history = []
    with store.read_db() as db:
        turn = db.execute(
            "SELECT m.id,m.prior_message_id,t.session_id FROM messages m JOIN local_voice_turns t "
            "ON t.account_id=m.account_id AND t.event_id=m.event_id JOIN normal_turns n "
            "ON n.account_id=m.account_id AND n.event_id=m.event_id WHERE m.account_id=? "
            "AND m.event_id=? AND m.role='user' AND t.state='generating' AND NOT EXISTS "
            "(SELECT 1 FROM messages mid WHERE mid.account_id=m.account_id AND mid.id>m.prior_message_id AND mid.id<m.id)",
            (owner, event_id),
        ).fetchone()
        if not turn or not current_db(db, owner, event_id):
            return None
        prior = turn["prior_message_id"]
        # Follow the message actually present at intake. Never search past an
        # unrelated turn or use generated, interrupted, private or unseen text.
        for _ in range(8):
            row = db.execute(
                "SELECT a.content AS reply,u.content AS prompt,u.prior_message_id,t.event_id FROM messages a "
                "JOIN messages u ON u.account_id=a.account_id AND u.event_id=a.event_id AND u.role='user' "
                "JOIN local_voice_turns t ON t.account_id=a.account_id AND t.event_id=a.event_id "
                "JOIN normal_turns n ON n.account_id=t.account_id AND n.event_id=t.event_id "
                "WHERE a.id=? AND a.account_id=? AND a.role='assistant' AND a.journal_reply=0 "
                "AND t.session_id=? AND t.action_id IS NULL AND t.state IN ('displayed','played') "
                "AND (t.state='displayed' OR t.heard=length(a.content)) "
                "AND NOT EXISTS (SELECT 1 FROM messages mid WHERE mid.account_id=a.account_id "
                "AND mid.id>u.id AND mid.id<a.id)",
                (prior, owner, turn["session_id"]),
            ).fetchone()
            if (
                not row
                or not current_db(db, owner, row["event_id"])
                or not same_focus(db, owner, event_id, row["event_id"])
            ):
                return None
            prompt = _text(row["prompt"])
            history.append((prompt, row["reply"]))
            if not _change(prompt):
                break
            prior = row["prior_message_id"]
        else:
            return None

    params = dict(channel="voice", now=now, timezone_name=account["timezone"])
    source, verified = None, None
    for prompt, reply in reversed(history):
        if source is None:
            source = prompt
            verified = answer(source, account["preferences"], **params)
        else:
            source, verified = _apply(source, verified, _change(prompt), account["preferences"], params)
        if (
            not verified
            or verified.route not in {"arithmetic", "tip", "a5-gear-speeds"}
            or verified.text != reply
        ):
            return None
    return _apply(source, verified, change, account["preferences"], params)[1]

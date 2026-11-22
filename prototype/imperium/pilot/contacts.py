"""Owner-confirmed local contacts. A contact supplies identity, never permission."""

import json
import math
import re
import secrets
import unicodedata

from .contracts import ProviderError
from .policy import MAIL_ALIAS, owner_mail_alias
from .store import utc


CONFIRMATION_NEEDED = "mail-contact-needs-confirmation"
CONFIRMATION_REPLY = "I couldn't confirm the recipient against your saved contact. Please check the address and repeat the request."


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


def for_turn(store, account_id, text):
    with store.db() as db:
        row = _resolve(db, account_id, text, store.clock())
        return dict(row) if row is not None else None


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
    if contact is None:
        if revision_id is None:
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
    source = db.execute(
        "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
        (account_id, event_id),
    ).fetchone()
    live = _resolve(db, account_id, source[0], now) if source is not None else None
    if live is None or dict(live) != contact or contact["address"] != arguments.get("to"):
        raise ProviderError(CONFIRMATION_NEEDED)
    return {"mail_contact": {key: contact[key] for key in ("alias_key", "revision")}}


def current(db, account_id, args, now):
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

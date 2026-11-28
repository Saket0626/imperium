"""Independent, finite host-admitted Contacts grant; never reuse other Google keys."""

import math

from .external_read_connection import ExternalReadGrantStore
from .google_contacts_provider import (
    NAMESPACE,
    SCOPES,
    ContactsGrant,
    ContactBinding,
    _SUBJECT,
    _TOKEN,
    admitted_contacts,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "scopes",
        "contacts",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, scopes, rows, token, expiry = (
        fields[key] for key in ("subject", "scopes", "contacts", "access_token", "expires_at")
    )
    if type(subject) is not str or not _SUBJECT.fullmatch(subject):
        raise ValueError()
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if type(rows) is not list or any(
        type(row) is not dict or set(row) != {"resource_name", "source_id"} for row in rows
    ):
        raise ValueError()
    selected = admitted_contacts(
        tuple(ContactBinding(row["resource_name"], row["source_id"]) for row in rows)
    )
    if type(token) is not str or not 1 <= len(token) <= 4096 or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= 0:
        raise ValueError()
    return {
        "subject": subject,
        "scopes": sorted(SCOPES),
        "contacts": [{"resource_name": name, "source_id": selected[name]} for name in sorted(selected)],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return ContactsGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(ContactBinding(row["resource_name"], row["source_id"]) for row in fields["contacts"]),
        fields["access_token"],
        fields["expires_at"],
    )


class GoogleContactsConnectionStore(ExternalReadGrantStore):
    """Trusted host publication only; separate admission epoch and protected state."""

    def __init__(self, directory, key, *, current_epoch, on_change, clock=None):
        super().__init__(
            directory,
            key,
            namespace=NAMESPACE,
            validate_credentials=_validate,
            materialize=_materialize,
            current_epoch=current_epoch,
            on_change=on_change,
            **({"clock": clock} if clock is not None else {}),
        )

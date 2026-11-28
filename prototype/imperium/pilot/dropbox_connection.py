"""Independent protected Dropbox user-linked metadata grant; no token acquisition."""

from dataclasses import asdict
import math
from .external_read_connection import ExternalReadGrantStore
from .dropbox_provider import (
    DropboxGrant,
    DropboxItemBinding,
    NAMESPACE,
    SCOPES,
    _SUBJECT,
    _TOKEN,
    _match,
    root_binding,
    admitted_items,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "root",
        "scopes",
        "items",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject = fields["subject"]
    if not _match(subject, _SUBJECT):
        raise ValueError()
    root = root_binding(fields["root"])
    scopes = fields["scopes"]
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(set(scopes)) != len(scopes)
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if type(fields["items"]) is not list:
        raise ValueError()
    rows = []
    for row in fields["items"]:
        if type(row) is not dict or set(row) != {"item_id", "kind"}:
            raise ValueError()
        rows.append(DropboxItemBinding(row["item_id"], row["kind"]))
    items = admitted_items(tuple(rows))
    token, expiry = fields["access_token"], fields["expires_at"]
    if (
        not _match(token, _TOKEN)
        or type(expiry) not in (int, float)
        or not math.isfinite(expiry)
        or not 0 < expiry <= 253402300799
    ):
        raise ValueError()
    return {
        "subject": subject,
        "root": asdict(root),
        "scopes": sorted(SCOPES),
        "items": [{"item_id": identifier, "kind": items[identifier]} for identifier in sorted(items)],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return DropboxGrant(
        NAMESPACE,
        account,
        fields["subject"],
        root_binding(fields["root"]),
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(DropboxItemBinding(**row) for row in fields["items"]),
        fields["access_token"],
        fields["expires_at"],
    )


class DropboxConnectionStore(ExternalReadGrantStore):
    """Trusted host publication after exact independent scoped consent and review."""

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

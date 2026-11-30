"""Separate exact protected delegated Microsoft Lists grant."""

import math
from .external_read_connection import ExternalReadGrantStore
from .microsoft_lists_provider import (
    NAMESPACE,
    SCOPES,
    MAX_TOKEN,
    PERSONAL_TENANT,
    MicrosoftListsGrant,
    ItemBinding,
    _TOKEN,
    admitted_items,
    principal_id,
    site_id,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "tenant_id",
        "site_id",
        "list_id",
        "client_id",
        "scopes",
        "items",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    pins = {key: principal_id(fields[key]) for key in ("subject", "tenant_id", "list_id", "client_id")}
    pins["site_id"] = site_id(fields["site_id"])
    scopes, rows, token, expiry = (fields[k] for k in ("scopes", "items", "access_token", "expires_at"))
    if (
        pins["tenant_id"] == PERSONAL_TENANT
        or type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
        or type(rows) is not list
        or any(type(row) is not dict or set(row) != {"item_id", "unique_id"} for row in rows)
        or type(token) is not str
        or not 8 <= len(token) <= MAX_TOKEN
        or not _TOKEN.fullmatch(token)
        or type(expiry) not in (int, float)
        or not 0 < expiry <= 253402300799
        or not math.isfinite(expiry)
    ):
        raise ValueError()
    items = tuple(ItemBinding(row["item_id"], principal_id(row["unique_id"])) for row in rows)
    admitted_items(items)
    return pins | {
        "scopes": sorted(SCOPES),
        "items": [{"item_id": row.item_id, "unique_id": row.unique_id} for row in sorted(items)],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, f):
    return MicrosoftListsGrant(
        NAMESPACE,
        account,
        f["subject"],
        f["tenant_id"],
        f["site_id"],
        f["list_id"],
        f["client_id"],
        revision,
        epoch,
        frozenset(f["scopes"]),
        tuple(ItemBinding(**row) for row in f["items"]),
        f["access_token"],
        f["expires_at"],
    )


class MicrosoftListsConnectionStore(ExternalReadGrantStore):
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

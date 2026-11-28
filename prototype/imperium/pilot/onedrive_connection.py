"""Independent protected OneDrive delegated metadata grant; no setup or refresh."""

import math

from .external_read_connection import ExternalReadGrantStore
from .onedrive_provider import (
    NAMESPACE,
    SCOPES,
    MAX_TOKEN,
    OneDriveGrant,
    _TOKEN,
    admitted_items,
    principal_id,
    opaque_id,
    ItemBinding,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "tenant_id",
        "scopes",
        "items",
        "drive_id",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, tenant, scopes, rows, token, expiry = (
        fields[key] for key in ("subject", "tenant_id", "scopes", "items", "access_token", "expires_at")
    )
    subject, tenant = principal_id(subject), principal_id(tenant)
    drive_id = opaque_id(fields["drive_id"])
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if type(rows) is not list:
        raise ValueError()
    if any(type(row) is not dict or set(row) != {"item_id", "kind"} for row in rows):
        raise ValueError()
    selected = admitted_items(tuple(ItemBinding(row["item_id"], row["kind"]) for row in rows))
    if type(token) is not str or not 8 <= len(token) <= MAX_TOKEN or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not 0 < expiry <= 253402300799 or not math.isfinite(expiry):
        raise ValueError()
    return {
        "subject": subject,
        "tenant_id": tenant,
        "scopes": sorted(SCOPES),
        "drive_id": drive_id,
        "items": [{"item_id": identifier, "kind": kind} for identifier, kind in sorted(selected.items())],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return OneDriveGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["tenant_id"],
        fields["drive_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(ItemBinding(row["item_id"], row["kind"]) for row in fields["items"]),
        fields["access_token"],
        fields["expires_at"],
    )


class OneDriveConnectionStore(ExternalReadGrantStore):
    """Trusted host publication only after separate verified delegated consent and owner review."""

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

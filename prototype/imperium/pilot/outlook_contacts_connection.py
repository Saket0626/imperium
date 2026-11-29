"""Independent protected Outlook delegated contacts metadata grant; no setup or refresh."""

import math

from .external_read_connection import ExternalReadGrantStore
from .outlook_contacts_provider import (
    NAMESPACE,
    SCOPES,
    MAX_TOKEN,
    OutlookContactsGrant,
    _TOKEN,
    admitted_ids,
    principal_id,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "tenant_id",
        "scopes",
        "contact_ids",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, tenant, scopes, rows, token, expiry = (
        fields[key] for key in ("subject", "tenant_id", "scopes", "contact_ids", "access_token", "expires_at")
    )
    subject, tenant = principal_id(subject), principal_id(tenant)
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if type(rows) is not list:
        raise ValueError()
    selected = admitted_ids(tuple(rows))
    if type(token) is not str or not 8 <= len(token) <= MAX_TOKEN or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not 0 < expiry <= 253402300799 or not math.isfinite(expiry):
        raise ValueError()
    return {
        "subject": subject,
        "tenant_id": tenant,
        "scopes": sorted(SCOPES),
        "contact_ids": sorted(selected),
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return OutlookContactsGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["tenant_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["contact_ids"]),
        fields["access_token"],
        fields["expires_at"],
    )


class OutlookContactsConnectionStore(ExternalReadGrantStore):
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

"""Separate exact delegated Microsoft Shifts protected grant."""

import math
from .external_read_connection import ExternalReadGrantStore
from .microsoft_shifts_provider import (
    NAMESPACE,
    SCOPES,
    ENTITLEMENT,
    MAX_TOKEN,
    PERSONAL_TENANT,
    MicrosoftShiftsGrant,
    _TOKEN,
    admitted_ids,
    principal_id,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "tenant_id",
        "team_id",
        "client_id",
        "scopes",
        "shift_ids",
        "entitlement",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    pins = {key: principal_id(fields[key]) for key in ("subject", "tenant_id", "team_id", "client_id")}
    scopes, rows, token, expiry = (fields[k] for k in ("scopes", "shift_ids", "access_token", "expires_at"))
    if (
        pins["tenant_id"] == PERSONAL_TENANT
        or fields["entitlement"] != ENTITLEMENT
        or type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
        or type(rows) is not list
        or type(token) is not str
        or not 8 <= len(token) <= MAX_TOKEN
        or not _TOKEN.fullmatch(token)
        or type(expiry) not in (int, float)
        or not 0 < expiry <= 253402300799
        or not math.isfinite(expiry)
    ):
        raise ValueError()
    return pins | {
        "scopes": sorted(SCOPES),
        "shift_ids": sorted(admitted_ids(tuple(rows))),
        "entitlement": ENTITLEMENT,
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return MicrosoftShiftsGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["tenant_id"],
        fields["team_id"],
        fields["client_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["shift_ids"]),
        fields["entitlement"],
        fields["access_token"],
        fields["expires_at"],
    )


class MicrosoftShiftsConnectionStore(ExternalReadGrantStore):
    """Trusted host publish only after separate actual delegated consent/admission."""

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

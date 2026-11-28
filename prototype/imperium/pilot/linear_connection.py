"""Independent protected Linear delegated read-only grant; no setup or refresh."""

import math

from .external_read_connection import ExternalReadGrantStore
from .linear_provider import (
    NAMESPACE,
    SCOPES,
    MAX_TOKEN,
    LinearGrant,
    _TOKEN,
    admitted_projects,
    uuid_id,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "organization_id",
        "scopes",
        "project_ids",
        "actor",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, organization, scopes, rows, token, expiry = (
        fields[key]
        for key in ("subject", "organization_id", "scopes", "project_ids", "access_token", "expires_at")
    )
    subject, organization = uuid_id(subject), uuid_id(organization)
    if fields["actor"] != "user":
        raise ValueError()
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if type(rows) is not list:
        raise ValueError()
    selected = admitted_projects(tuple(rows))
    if type(token) is not str or not 8 <= len(token) <= MAX_TOKEN or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not 0 < expiry <= 253402300799 or not math.isfinite(expiry):
        raise ValueError()
    return {
        "subject": subject,
        "organization_id": organization,
        "scopes": sorted(SCOPES),
        "project_ids": sorted(selected),
        "actor": "user",
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return LinearGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["organization_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["project_ids"]),
        fields["actor"],
        fields["access_token"],
        fields["expires_at"],
    )


class LinearConnectionStore(ExternalReadGrantStore):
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

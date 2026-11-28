"""Independent protected Asana delegated read-only grant; no setup or refresh."""

import math

from .external_read_connection import ExternalReadGrantStore
from .asana_provider import (
    NAMESPACE,
    SCOPES,
    MAX_TOKEN,
    AsanaGrant,
    _TOKEN,
    admitted_projects,
    gid,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "workspace_id",
        "scopes",
        "project_ids",
        "client_id",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, organization, scopes, rows, token, expiry = (
        fields[key]
        for key in ("subject", "workspace_id", "scopes", "project_ids", "access_token", "expires_at")
    )
    subject, organization = gid(subject), gid(organization)
    client_id = gid(fields["client_id"])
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
        "workspace_id": organization,
        "scopes": sorted(SCOPES),
        "project_ids": sorted(selected),
        "client_id": client_id,
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return AsanaGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["workspace_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["project_ids"]),
        fields["client_id"],
        fields["access_token"],
        fields["expires_at"],
    )


class AsanaConnectionStore(ExternalReadGrantStore):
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

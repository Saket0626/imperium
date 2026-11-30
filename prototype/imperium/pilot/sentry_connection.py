"""Independent protected Sentry user organization OAuth grant."""

import math
from .external_read_connection import ExternalReadGrantStore
from .sentry_provider import (
    NAMESPACE,
    SCOPES,
    REGIONS,
    SentryGrant,
    _CLIENT,
    _TOKEN,
    _matches,
    resource_id,
    admitted_ids,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "organization_id",
        "client_id",
        "region",
        "scopes",
        "project_ids",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, org = resource_id(fields["subject"]), resource_id(fields["organization_id"])
    client, region, scopes, rows, token, expiry = (
        fields[k] for k in ("client_id", "region", "scopes", "project_ids", "access_token", "expires_at")
    )
    if (
        not _matches(client, _CLIENT)
        or type(region) is not str
        or region not in REGIONS
        or scopes != ["org:read"]
        or type(rows) is not list
        or type(token) is not str
        or not 1 <= len(token) <= 4096
        or not _TOKEN.fullmatch(token)
        or type(expiry) not in (int, float)
        or not 0 < expiry <= 253402300799
        or not math.isfinite(expiry)
    ):
        raise ValueError()
    return {
        "subject": subject,
        "organization_id": org,
        "client_id": client,
        "region": region,
        "scopes": sorted(SCOPES),
        "project_ids": sorted(admitted_ids(tuple(rows))),
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, f):
    return SentryGrant(
        NAMESPACE,
        account,
        f["subject"],
        f["organization_id"],
        f["client_id"],
        f["region"],
        revision,
        epoch,
        frozenset(f["scopes"]),
        tuple(f["project_ids"]),
        f["access_token"],
        f["expires_at"],
    )


class SentryConnectionStore(ExternalReadGrantStore):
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

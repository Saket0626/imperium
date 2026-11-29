"""Independent finite protected Airtable read admission, no PAT or refresh."""

import math

from .external_read_connection import ExternalReadGrantStore
from .airtable_provider import (
    NAMESPACE,
    SCOPES,
    AirtableGrant,
    TableBinding,
    _TOKEN,
    MAX_TOKEN,
    admitted_targets,
    resource_id,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "scopes",
        "targets",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, scopes, rows, token, expiry = (
        fields[k] for k in ("subject", "scopes", "targets", "access_token", "expires_at")
    )
    resource_id(subject, "usr")
    if type(scopes) is not list or scopes != sorted(SCOPES) or type(rows) is not list:
        raise ValueError()
    bindings = []
    for row in rows:
        if (
            type(row) is not dict
            or set(row) != {"base_id", "table_id", "field_ids"}
            or type(row["field_ids"]) is not list
        ):
            raise ValueError()
        bindings.append(TableBinding(row["base_id"], row["table_id"], tuple(row["field_ids"])))
    targets = admitted_targets(tuple(bindings))
    if type(token) is not str or len(token) > MAX_TOKEN or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or not 0 < expiry <= 253402300799:
        raise ValueError()
    return {
        "subject": subject,
        "scopes": sorted(SCOPES),
        "targets": [
            {"base_id": base, "table_id": table, "field_ids": sorted(ids)}
            for (base, table), ids in sorted(targets.items())
        ],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return AirtableGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(
            TableBinding(row["base_id"], row["table_id"], tuple(row["field_ids"]))
            for row in fields["targets"]
        ),
        fields["access_token"],
        fields["expires_at"],
    )


class AirtableConnectionStore(ExternalReadGrantStore):
    """Trusted host publish only; actual OAuth client setup remains separate."""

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

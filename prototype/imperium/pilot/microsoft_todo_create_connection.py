"""Independent protected Microsoft To Do create grant lifecycle.

The generic encrypted namespace CAS primitive is provider-agnostic; this
write scope is separate and never registered in the read-only provider catalog.
Publication is trusted host-only and not consent or action authority.
"""

import math
from .external_read_connection import ExternalReadGrantStore
from .microsoft_todo_create_provider import NAMESPACE, SCOPES, MicrosoftTodoCreateGrant
from .microsoft_todo_provider import _TOKEN, MAX_TOKEN, principal_id
from .microsoft_todo_create_provider import admitted_ids


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "tenant_id",
        "scopes",
        "list_ids",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, tenant, scopes, rows, token, expiry = (
        fields[key] for key in ("subject", "tenant_id", "scopes", "list_ids", "access_token", "expires_at")
    )
    subject, tenant = principal_id(subject), principal_id(tenant)
    if (
        type(scopes) is not list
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
    selected = admitted_ids(tuple(rows))
    return {
        "subject": subject,
        "tenant_id": tenant,
        "scopes": sorted(SCOPES),
        "list_ids": sorted(selected),
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return MicrosoftTodoCreateGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["tenant_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["list_ids"]),
        fields["access_token"],
        fields["expires_at"],
    )


class MicrosoftTodoCreateConnectionStore(ExternalReadGrantStore):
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

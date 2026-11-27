"""Protected lifecycle for independently verified delegated Microsoft To Do grants.

The setup authority must validate the Microsoft ID token and the access-token
response's delegated Graph scope before using this host-only manager. This
module does not acquire/introspect a token, grant consent, or refresh it.
"""

import math

from .external_read_connection import ExternalReadGrantStore
from .microsoft_todo_provider import (
    MAX_LISTS,
    MAX_TOKEN,
    MicrosoftTodoGrant,
    NAMESPACE,
    SCOPES,
    TodoListBinding,
    _TOKEN,
    _bindings,
    list_id,
    list_name,
    principal_id,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "tenant_id",
        "scopes",
        "lists",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, tenant, scopes, lists, token, expiry = (
        fields[name] for name in ("subject", "tenant_id", "scopes", "lists", "access_token", "expires_at")
    )
    subject, tenant = principal_id(subject), principal_id(tenant)
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(set(scopes))
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if type(lists) is not list or not 1 <= len(lists) <= MAX_LISTS:
        raise ValueError()
    rows = []
    for item in lists:
        if type(item) is not dict or set(item) != {"id", "display_name"}:
            raise ValueError()
        rows.append(TodoListBinding(list_id(item["id"]), list_name(item["display_name"])))
    bindings = tuple(sorted(rows, key=lambda row: row.list_id))
    _bindings(bindings)
    if type(token) is not str or not 8 <= len(token) <= MAX_TOKEN or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= 0:
        raise ValueError()
    return {
        "subject": subject,
        "tenant_id": tenant,
        "scopes": sorted(SCOPES),
        "lists": [{"id": row.list_id, "display_name": row.display_name} for row in bindings],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return MicrosoftTodoGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["tenant_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(TodoListBinding(item["id"], item["display_name"]) for item in fields["lists"]),
        fields["access_token"],
        fields["expires_at"],
    )


class MicrosoftTodoConnectionStore(ExternalReadGrantStore):
    """Independent tenant/principal/list-bound protected read grant."""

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

"""Independent protected Google Tasks create grant lifecycle.

The generic encrypted namespace CAS primitive is provider-agnostic; this
write scope is separate and never registered in the read-only provider catalog.
Publication is trusted host-only and not consent or action authority.
"""

import math
from .external_read_connection import ExternalReadGrantStore
from .google_tasks_create_provider import NAMESPACE, SCOPES, GoogleTasksCreateGrant
from .google_tasks_provider import _SUBJECT, _TOKEN, admitted_ids


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "scopes",
        "tasklist_ids",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, scopes, rows, token, expiry = (
        fields[key] for key in ("subject", "scopes", "tasklist_ids", "access_token", "expires_at")
    )
    if (
        type(subject) is not str
        or not _SUBJECT.fullmatch(subject)
        or type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
        or type(rows) is not list
        or type(token) is not str
        or not 1 <= len(token) <= 4096
        or not _TOKEN.fullmatch(token)
        or type(expiry) not in (int, float)
        or not 0 < expiry <= 253402300799
        or not math.isfinite(expiry)
    ):
        raise ValueError()
    selected = admitted_ids(tuple(rows))
    return {
        "subject": subject,
        "scopes": sorted(SCOPES),
        "tasklist_ids": sorted(selected),
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return GoogleTasksCreateGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["tasklist_ids"]),
        fields["access_token"],
        fields["expires_at"],
    )


class GoogleTasksCreateConnectionStore(ExternalReadGrantStore):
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

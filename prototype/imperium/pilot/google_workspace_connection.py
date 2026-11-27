"""Workspace specialization of the protected read-grant lifecycle.

Host-only after independent, explicit OAuth consent and identity verification.
This manager has no existing-Google token fallback, consent acquisition, refresh,
provider I/O, or action permission. It uses its own namespace/database/key.
"""

import math

from .external_read_connection import ExternalReadGrantStore
from .contracts import ProviderError
from .google_workspace_provider import (
    DOCS_READ_SCOPE,
    DRIVE_METADATA_SCOPE,
    IDENTITY_EMAIL,
    IDENTITY_SCOPE,
    NAMESPACE,
    SCOPES,
    WorkspaceGrant,
    _SUBJECT,
    _TOKEN,
)

_UNSET = object()


def _validate(fields):
    if type(fields) is not dict or set(fields) != {"subject", "scopes", "access_token", "expires_at"}:
        raise ValueError()
    subject, scopes, token, expiry = (
        fields[name] for name in ("subject", "scopes", "access_token", "expires_at")
    )
    if type(subject) is not str or not _SUBJECT.fullmatch(subject):
        raise ValueError()
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(set(scopes))
    ):
        raise ValueError()
    granted = frozenset(scopes)
    if (
        not {IDENTITY_SCOPE, IDENTITY_EMAIL} <= granted
        or not granted <= SCOPES
        or not granted & {DRIVE_METADATA_SCOPE, DOCS_READ_SCOPE}
    ):
        raise ValueError()
    if type(token) is not str or not 1 <= len(token) <= 4096 or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= 0:
        raise ValueError()
    return {"subject": subject, "scopes": sorted(granted), "access_token": token, "expires_at": expiry}


def _materialize(account, revision, epoch, fields):
    return WorkspaceGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        fields["access_token"],
        fields["expires_at"],
    )


class WorkspaceConnectionStore(ExternalReadGrantStore):
    """Independent admitted Google Workspace grant, not the Gmail/Calendar one."""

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

    def publish(
        self,
        account_id,
        *,
        expected_revision,
        expected_epoch,
        credentials=_UNSET,
        subject=_UNSET,
        scopes=_UNSET,
        access_token=_UNSET,
        expires_at=_UNSET,
    ):
        # Preserve the generic host API while also supporting explicit Workspace
        # fields. Both forms pass the same closed provider credential validator;
        # mixing them could make the admitted identity ambiguous and is refused.
        fields = (subject, scopes, access_token, expires_at)
        if credentials is not _UNSET:
            if any(value is not _UNSET for value in fields):
                raise ProviderError("read-grant-credential-invalid")
        else:
            if any(value is _UNSET for value in fields):
                raise ProviderError("read-grant-credential-invalid")
            scope_values = list(scopes) if type(scopes) in (tuple, list, frozenset) else None
            credentials = {
                "subject": subject,
                "scopes": scope_values,
                "access_token": access_token,
                "expires_at": expires_at,
            }
        return super().publish(
            account_id,
            expected_revision=expected_revision,
            expected_epoch=expected_epoch,
            credentials=credentials,
        )

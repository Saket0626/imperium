"""Separate exact protected owner Smartsheet expiring OAuth grant."""

import math
from .contracts import ProviderError
from .external_read_connection import ExternalReadGrantStore
from .smartsheet_provider import (
    NAMESPACE,
    SCOPES,
    MAX_LEASE,
    HOSTS,
    SmartsheetGrant,
    _SUBJECT,
    _CLIENT,
    _ID,
    _TOKEN,
    _matches,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "smartsheet_account_id",
        "client_id",
        "api_host",
        "sheet_id",
        "row_id",
        "column_id",
        "scopes",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, account, client, host, sheet, row, col, scopes, token, expiry = (
        fields[k]
        for k in (
            "subject",
            "smartsheet_account_id",
            "client_id",
            "api_host",
            "sheet_id",
            "row_id",
            "column_id",
            "scopes",
            "access_token",
            "expires_at",
        )
    )
    if (
        not _matches(subject, _SUBJECT)
        or not _matches(account, _SUBJECT)
        or not _matches(client, _CLIENT)
        or type(host) is not str
        or host not in HOSTS
        or any(
            not _matches(v, _ID) or int(v) > 9223372036854775807 for v in (subject, account, sheet, row, col)
        )
        or type(scopes) is not list
        or any(type(x) is not str for x in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
        or type(token) is not str
        or not 1 <= len(token) <= 4096
        or not _TOKEN.fullmatch(token)
        or type(expiry) not in (int, float)
        or not 0 < expiry <= 253402300799
        or not math.isfinite(expiry)
    ):
        raise ValueError()
    return fields | {"scopes": sorted(SCOPES)}


def _materialize(account, revision, epoch, f):
    return SmartsheetGrant(
        NAMESPACE,
        account,
        f["subject"],
        f["smartsheet_account_id"],
        f["client_id"],
        f["api_host"],
        f["sheet_id"],
        f["row_id"],
        f["column_id"],
        revision,
        epoch,
        frozenset(f["scopes"]),
        f["access_token"],
        f["expires_at"],
    )


class SmartsheetConnectionStore(ExternalReadGrantStore):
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

    def publish(self, account_id, *, expected_revision, expected_epoch, credentials):
        checked = self._canonical_credentials(credentials)
        now = self._now()
        if not now < checked["expires_at"] <= now + MAX_LEASE:
            raise ProviderError("smartsheet-grant-expiry-invalid")
        return super().publish(
            account_id,
            expected_revision=expected_revision,
            expected_epoch=expected_epoch,
            credentials=checked,
        )

    def _current(self, account):
        grant, status = super()._current(account)
        if grant is not None and grant.expires_at > self._now() + MAX_LEASE:
            return None, status | {
                "connected": False,
                "reason": "grant-expiry-invalid",
                "scopes": [],
                "expires_at": None,
            }
        return grant, status

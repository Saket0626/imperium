"""Protected independent Sheets grant, with no existing-Google fallback."""

import math

from .external_read_connection import ExternalReadGrantStore
from .google_sheets_provider import NAMESPACE, SCOPES, SheetsGrant, _SUBJECT, _TOKEN, admitted_ids


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "scopes",
        "spreadsheet_ids",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, scopes, ids, token, expiry = (
        fields[key] for key in ("subject", "scopes", "spreadsheet_ids", "access_token", "expires_at")
    )
    if type(subject) is not str or not _SUBJECT.fullmatch(subject):
        raise ValueError()
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if type(ids) is not list:
        raise ValueError()
    selected = admitted_ids(tuple(ids))
    if type(token) is not str or not 1 <= len(token) <= 4096 or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= 0:
        raise ValueError()
    return {
        "subject": subject,
        "scopes": sorted(SCOPES),
        "spreadsheet_ids": sorted(selected),
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return SheetsGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["spreadsheet_ids"]),
        fields["access_token"],
        fields["expires_at"],
    )


class SheetsConnectionStore(ExternalReadGrantStore):
    """Only trusted host publication; namespace and key isolated from Workspace."""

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

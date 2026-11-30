"""Independent finite Google Analytics host-admitted read grant; separate protected key."""

import math

from .external_read_connection import ExternalReadGrantStore
from .google_analytics_provider import (
    NAMESPACE,
    SCOPES,
    GoogleAnalyticsGrant,
    _SUBJECT,
    _TOKEN,
    admitted_ids,
    _ID,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "analytics_account_id",
        "scopes",
        "property_ids",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, scopes, rows, token, expiry = (
        fields[key] for key in ("subject", "scopes", "property_ids", "access_token", "expires_at")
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
    if type(fields["analytics_account_id"]) is not str or not _ID.fullmatch(fields["analytics_account_id"]):
        raise ValueError()
    if type(rows) is not list:
        raise ValueError()
    selected = admitted_ids(tuple(rows))
    if type(token) is not str or not 1 <= len(token) <= 4096 or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not 0 < expiry <= 253402300799 or not math.isfinite(expiry):
        raise ValueError()
    return {
        "subject": subject,
        "analytics_account_id": fields["analytics_account_id"],
        "scopes": sorted(SCOPES),
        "property_ids": sorted(selected),
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return GoogleAnalyticsGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["analytics_account_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["property_ids"]),
        fields["access_token"],
        fields["expires_at"],
    )


class GoogleAnalyticsConnectionStore(ExternalReadGrantStore):
    """Trusted host publication only, not consent acquisition or assistant permission."""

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

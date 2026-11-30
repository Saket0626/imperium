"""Separate exact protected Zotero personal-library read key with local expiry."""

import math
from .contracts import ProviderError
from .external_read_connection import ExternalReadGrantStore
from .zotero_provider import (
    NAMESPACE,
    SCOPES,
    MAX_LEASE,
    ITEM_TYPES,
    ZoteroGrant,
    _SUBJECT,
    _ID,
    _TOKEN,
    _matches,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "item_key",
        "item_type",
        "scopes",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, item, kind, scopes, token, expiry = (
        fields[k]
        for k in (
            "subject",
            "item_key",
            "item_type",
            "scopes",
            "access_token",
            "expires_at",
        )
    )
    if (
        not _matches(subject, _SUBJECT)
        or not _matches(item, _ID)
        or type(kind) is not str
        or kind not in ITEM_TYPES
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
    return ZoteroGrant(
        NAMESPACE,
        account,
        f["subject"],
        f["item_key"],
        f["item_type"],
        revision,
        epoch,
        frozenset(f["scopes"]),
        f["access_token"],
        f["expires_at"],
    )


class ZoteroConnectionStore(ExternalReadGrantStore):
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
            raise ProviderError("zotero-local-admission-expiry-invalid")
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
                "reason": "local-admission-expiry-invalid",
                "scopes": [],
                "expires_at": None,
            }
        return grant, status

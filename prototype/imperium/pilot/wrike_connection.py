"""Separate exact protected owner Wrike expiring OAuth grant."""

import math
from .external_read_connection import ExternalReadGrantStore
from .wrike_provider import NAMESPACE, SCOPES, HOSTS, WrikeGrant, _SUBJECT, _CLIENT, _ID, _TOKEN, _matches


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "wrike_account_id",
        "client_id",
        "api_host",
        "schedule_id",
        "scopes",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, account, client, host, schedule, scopes, token, expiry = (
        fields[k]
        for k in (
            "subject",
            "wrike_account_id",
            "client_id",
            "api_host",
            "schedule_id",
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
        or not _matches(schedule, _ID)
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
    return WrikeGrant(
        NAMESPACE,
        account,
        f["subject"],
        f["wrike_account_id"],
        f["client_id"],
        f["api_host"],
        f["schedule_id"],
        revision,
        epoch,
        frozenset(f["scopes"]),
        f["access_token"],
        f["expires_at"],
    )


class WrikeConnectionStore(ExternalReadGrantStore):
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

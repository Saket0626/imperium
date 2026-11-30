"""Finite separate Zoom user-managed OAuth self-meeting admission."""
import math

from .external_read_connection import ExternalReadGrantStore
from .zoom_provider import NAMESPACE, SCOPES, ZoomGrant, _TOKEN, MAX_TOKEN, admitted_targets, zoom_id


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject", "zoom_account_id", "scopes", "targets", "access_token", "expires_at",
    }:
        raise ValueError()
    subject = zoom_id(fields["subject"])
    tenant = zoom_id(fields["zoom_account_id"])
    token, expiry = fields["access_token"], fields["expires_at"]
    if (type(fields["scopes"]) is not list or fields["scopes"] != sorted(SCOPES)
        or type(fields["targets"]) is not list
        or type(token) is not str or len(token) > MAX_TOKEN or not _TOKEN.fullmatch(token)
        or type(expiry) not in (int, float) or not math.isfinite(expiry) or not 0 < expiry <= 253402300799):
        raise ValueError()
    return {"subject": subject, "zoom_account_id": tenant, "scopes": sorted(SCOPES),
            "targets": list(admitted_targets(subject, tuple(fields["targets"]))),
            "access_token": token, "expires_at": expiry}


def _materialize(account, revision, epoch, fields):
    return ZoomGrant(NAMESPACE, account, fields["subject"], fields["zoom_account_id"], revision, epoch,
                     frozenset(fields["scopes"]), tuple(fields["targets"]), fields["access_token"], fields["expires_at"])


class ZoomConnectionStore(ExternalReadGrantStore):
    """Trusted host publication only; separate user-managed consent required."""

    def __init__(self, directory, key, *, current_epoch, on_change, clock=None):
        super().__init__(directory, key, namespace=NAMESPACE, validate_credentials=_validate,
                         materialize=_materialize, current_epoch=current_epoch, on_change=on_change,
                         **({"clock": clock} if clock is not None else {}))

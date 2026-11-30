"""Finite separate HubSpot OAuth read admission."""
import math
from .external_read_connection import ExternalReadGrantStore
from .hubspot_provider import NAMESPACE, SCOPES, HubSpotGrant, _TOKEN, MAX_TOKEN, admitted_targets, subject_id, client_id, _CLIENT


def _validate(fields):
    if type(fields) is not dict or set(fields) != {"subject", "portal_id", "app_id", "client_id", "scopes", "targets", "access_token", "client_secret", "expires_at"}:
        raise ValueError()
    subject = subject_id(fields["subject"])
    portal, app, client = subject_id(fields["portal_id"]), subject_id(fields["app_id"]), client_id(fields["client_id"])
    secret = fields["client_secret"]
    token, expiry = fields["access_token"], fields["expires_at"]
    if (type(fields["scopes"]) is not list or fields["scopes"] != sorted(SCOPES)
        or type(fields["targets"]) is not list
        or type(token) is not str or len(token) > MAX_TOKEN or not _TOKEN.fullmatch(token)
        or type(secret) is not str or not _CLIENT.fullmatch(secret)
        or type(expiry) not in (int, float) or not math.isfinite(expiry) or not 0 < expiry <= 253402300799):
        raise ValueError()
    return {"subject": subject, "portal_id": portal, "app_id": app, "client_id": client, "scopes": sorted(SCOPES),
            "targets": sorted(admitted_targets(tuple(fields["targets"]))),
            "access_token": token, "client_secret": secret, "expires_at": expiry}


def _materialize(account, revision, epoch, fields):
    return HubSpotGrant(NAMESPACE, account, fields["subject"], fields["portal_id"], fields["app_id"], fields["client_id"], revision, epoch,
                        frozenset(fields["scopes"]), tuple(fields["targets"]),
                        fields["access_token"], fields["client_secret"], fields["expires_at"])


class HubSpotConnectionStore(ExternalReadGrantStore):
    """Trusted host publication only; separate OAuth client and explicit consent required."""
    def __init__(self, directory, key, *, current_epoch, on_change, clock=None):
        super().__init__(directory, key, namespace=NAMESPACE, validate_credentials=_validate,
                         materialize=_materialize, current_epoch=current_epoch, on_change=on_change,
                         **({"clock": clock} if clock is not None else {}))

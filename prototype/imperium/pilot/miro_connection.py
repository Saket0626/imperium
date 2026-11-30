"""Finite separate Miro OAuth read admission."""
import math
from .external_read_connection import ExternalReadGrantStore
from .miro_provider import NAMESPACE, SCOPES, MiroGrant, _TOKEN, MAX_TOKEN, admitted_targets, subject_id


def _validate(fields):
    if type(fields) is not dict or set(fields) != {"subject", "team_id", "grant_context", "scopes", "targets", "access_token", "expires_at"}:
        raise ValueError()
    subject = subject_id(fields["subject"])
    team = subject_id(fields["team_id"])
    token, expiry = fields["access_token"], fields["expires_at"]
    if (fields["grant_context"] != "expiring-user-oauth" or type(fields["scopes"]) is not list or fields["scopes"] != sorted(SCOPES)
        or type(fields["targets"]) is not list
        or type(token) is not str or len(token) > MAX_TOKEN or not _TOKEN.fullmatch(token)
        or type(expiry) not in (int, float) or not math.isfinite(expiry) or not 0 < expiry <= 253402300799):
        raise ValueError()
    return {"subject": subject, "team_id": team, "grant_context": "expiring-user-oauth", "scopes": sorted(SCOPES),
            "targets": sorted(admitted_targets(tuple(fields["targets"]))),
            "access_token": token, "expires_at": expiry}


def _materialize(account, revision, epoch, fields):
    return MiroGrant(NAMESPACE, account, fields["subject"], fields["team_id"], fields["grant_context"], revision, epoch,
                        frozenset(fields["scopes"]), tuple(fields["targets"]),
                        fields["access_token"], fields["expires_at"])


class MiroConnectionStore(ExternalReadGrantStore):
    """Trusted host publication only; separate OAuth client and explicit consent required."""
    def __init__(self, directory, key, *, current_epoch, on_change, clock=None):
        super().__init__(directory, key, namespace=NAMESPACE, validate_credentials=_validate,
                         materialize=_materialize, current_epoch=current_epoch, on_change=on_change,
                         **({"clock": clock} if clock is not None else {}))

"""Independent protected Teams delegated basic channel metadata grant."""

import math
from .external_read_connection import ExternalReadGrantStore
from .microsoft_teams_provider import (
    NAMESPACE,
    SCOPES,
    MAX_TOKEN,
    PERSONAL_TENANT,
    MicrosoftTeamsGrant,
    ChannelBinding,
    _TOKEN,
    admitted_channels,
    principal_id,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "tenant_id",
        "scopes",
        "channels",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, tenant = principal_id(fields["subject"]), principal_id(fields["tenant_id"])
    row = fields["channels"]
    scopes = fields["scopes"]
    token = fields["access_token"]
    expiry = fields["expires_at"]
    if (
        tenant == PERSONAL_TENANT
        or type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
        or type(row) is not list
        or any(type(item) is not dict or set(item) != {"team_id", "channel_id"} for item in row)
        or type(token) is not str
        or not 8 <= len(token) <= MAX_TOKEN
        or not _TOKEN.fullmatch(token)
        or type(expiry) not in (int, float)
        or not 0 < expiry <= 253402300799
        or not math.isfinite(expiry)
    ):
        raise ValueError()
    selected = admitted_channels(
        tuple(ChannelBinding(principal_id(item["team_id"]), item["channel_id"]) for item in row)
    )
    return {
        "subject": subject,
        "tenant_id": tenant,
        "scopes": sorted(SCOPES),
        "channels": [{"team_id": item.team_id, "channel_id": item.channel_id} for item in sorted(selected)],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return MicrosoftTeamsGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["tenant_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(ChannelBinding(**row) for row in fields["channels"]),
        fields["access_token"],
        fields["expires_at"],
    )


class MicrosoftTeamsConnectionStore(ExternalReadGrantStore):
    """Trusted host publish only after separate actual delegated consent/admission."""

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

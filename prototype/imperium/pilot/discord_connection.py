"""Protected exact Discord bot read grant; no user token or setup acquisition."""

import math
from .external_read_connection import ExternalReadGrantStore
from .discord_provider import (
    DiscordGrant,
    NAMESPACE,
    SCOPES,
    METADATA_SCOPES,
    admitted_channels,
    snowflake,
    _TOKEN,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "guild_id",
        "application_id",
        "owner_user_id",
        "scopes",
        "channel_ids",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, guild, app, owner = (
        snowflake(fields[key]) for key in ("subject", "guild_id", "application_id", "owner_user_id")
    )
    if guild in (subject, app) or owner in (subject, guild, app):
        raise ValueError()
    scopes = fields["scopes"]
    if (
        type(scopes) is not list
        or any(type(item) is not str for item in scopes)
        or len(set(scopes)) != len(scopes)
        or frozenset(scopes) not in (METADATA_SCOPES, SCOPES)
    ):
        raise ValueError()
    if type(fields["channel_ids"]) is not list:
        raise ValueError()
    channels = sorted(admitted_channels(tuple(fields["channel_ids"])))
    if set(channels).intersection({subject, guild, app, owner}):
        raise ValueError()
    token, expiry = fields["access_token"], fields["expires_at"]
    if (
        type(token) is not str
        or not _TOKEN.fullmatch(token)
        or type(expiry) not in (int, float)
        or not math.isfinite(expiry)
        or not 0 < expiry <= 253402300799
    ):
        raise ValueError()
    return {
        "subject": subject,
        "guild_id": guild,
        "application_id": app,
        "owner_user_id": owner,
        "scopes": sorted(scopes),
        "channel_ids": channels,
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return DiscordGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["guild_id"],
        fields["application_id"],
        fields["owner_user_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["channel_ids"]),
        fields["access_token"],
        fields["expires_at"],
    )


class DiscordConnectionStore(ExternalReadGrantStore):
    """Trusted host only after independent guild bot installation and exact review."""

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

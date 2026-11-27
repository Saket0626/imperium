"""Independent protected lifecycle for exact Slack workspace bot read grants.

Host setup is separate: verified bot/team identity, explicit channel
membership, provider-read-only scopes and expiry must already be established.
No token acquisition, OAuth exchange, channel discovery or remote revoke.
"""

import math

from .external_read_connection import ExternalReadGrantStore
from .slack_provider import (
    SlackGrant,
    NAMESPACE,
    SCOPES,
    CHANNELS_READ,
    _SUBJECT,
    _TEAM,
    _BOT,
    _TOKEN,
    _channels,
    _matches,
    channel_id,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "team_id",
        "bot_id",
        "scopes",
        "channel_ids",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, team, bot = (fields[key] for key in ("subject", "team_id", "bot_id"))
    if not _matches(subject, _SUBJECT) or not _matches(team, _TEAM) or not _matches(bot, _BOT):
        raise ValueError()
    scopes = fields["scopes"]
    if (
        type(scopes) is not list
        or len(scopes) != len(set(scopes))
        or not all(type(item) is str for item in scopes)
    ):
        raise ValueError()
    granted = frozenset(scopes)
    if CHANNELS_READ not in granted or not granted <= SCOPES:
        raise ValueError()
    if type(fields["channel_ids"]) is not list:
        raise ValueError()
    channels = tuple(sorted(channel_id(value) for value in fields["channel_ids"]))
    _channels(channels)
    token, expiry = fields["access_token"], fields["expires_at"]
    if not _matches(token, _TOKEN):
        raise ValueError()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= 0:
        raise ValueError()
    return {
        "subject": subject,
        "team_id": team,
        "bot_id": bot,
        "scopes": sorted(granted),
        "channel_ids": list(channels),
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return SlackGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        fields["team_id"],
        fields["bot_id"],
        tuple(fields["channel_ids"]),
        fields["access_token"],
        fields["expires_at"],
    )


class SlackConnectionStore(ExternalReadGrantStore):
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

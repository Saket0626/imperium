"""Explicit Studio owner setting; only the existing channel wording override changes."""

from .profiles import PRESETS, preview_profile, update_preferences, validate_communication
from .store import encode
from .studio_reference_shelf import _eligible, _ERRORS
import json


VERSION = "vance-studio-wording-channels-v1"
CHANNELS = ("sms", "voice")


def projection(communication, scope):
    """Only closed preset identifiers and the fixed illustrative reference."""
    channels = communication["channel_profiles"]
    return {
        "version": VERSION,
        "scope": scope,
        "default": communication["wording_profile"],
        "sms": channels.get("sms"),
        "voice": channels.get("voice"),
        "samples": {profile: preview_profile(profile) for profile in PRESETS},
    }


def expectation(value):
    return (
        type(value) is dict
        and set(value) == {"default", "sms", "voice"}
        and type(value["default"]) is str
        and value["default"] in PRESETS
        and all(value[key] is None or type(value[key]) is str and value[key] in PRESETS for key in CHANNELS)
    )


def change(session, scope, generation, channel, profile, expected):
    """One compare-and-set of a single existing override, not a chat or provider action."""
    unavailable = {"status": "unavailable"}
    if type(channel) is not str or channel not in CHANNELS or not expectation(expected):
        return unavailable
    if profile is not None and (type(profile) is not str or profile not in PRESETS):
        return unavailable
    try:
        with session.lock, session.store.db(timeout=0.05) as db:
            db.execute("BEGIN IMMEDIATE")
            if not _eligible(session, scope, generation, db, session.store.clock()):
                return unavailable
            row = db.execute(
                "SELECT preferences FROM accounts WHERE id=? AND epoch=? AND enabled=1",
                (session.account_id, session.epoch),
            ).fetchone()
            if row is None:
                return unavailable
            preferences = json.loads(row[0])
            communication = validate_communication(preferences.get("communication", {}))
            before = projection(communication, scope)
            if any(before[key] != expected[key] for key in ("default", *CHANNELS)):
                return {"status": "changed", "view": before}
            if before[channel] == profile:
                return {"status": "unchanged", "view": before}
            channels = dict(communication["channel_profiles"])
            if profile is None:
                channels.pop(channel, None)
            else:
                channels[channel] = profile
            saved = update_preferences(preferences, {"communication": {"channel_profiles": channels}})
            if (
                db.execute(
                    "UPDATE accounts SET preferences=? WHERE id=? AND epoch=? AND enabled=1",
                    (encode(saved), session.account_id, session.epoch),
                ).rowcount
                != 1
            ):
                return unavailable
            db.execute(
                "INSERT INTO activity(account_id,event,detail,created) VALUES(?,'preferences-updated',?,?)",
                (
                    session.account_id,
                    encode(
                        {
                            "source": "studio-channel-wording",
                            "fields": [f"communication.channel_profiles.{channel}"],
                        }
                    ),
                    session.store.clock(),
                ),
            )
            return {"status": "saved", "view": projection(saved["communication"], scope)}
    except _ERRORS:
        return unavailable

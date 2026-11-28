"""Independent finite Google Slides exact presentation/page protected grant."""

import math
from .external_read_connection import ExternalReadGrantStore
from .google_slides_provider import (
    NAMESPACE,
    SCOPES,
    GoogleSlidesGrant,
    SlidesPresentationBinding,
    admitted_presentations,
    _SUBJECT,
    _TOKEN,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "scopes",
        "presentations",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, scopes, rows, token, expiry = (
        fields[key] for key in ("subject", "scopes", "presentations", "access_token", "expires_at")
    )
    if type(subject) is not str or not _SUBJECT.fullmatch(subject):
        raise ValueError()
    if (
        type(scopes) is not list
        or len(scopes) != len(SCOPES)
        or any(type(item) is not str for item in scopes)
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if type(rows) is not list:
        raise ValueError()
    bindings = []
    for row in rows:
        if (
            type(row) is not dict
            or set(row) != {"presentation_id", "page_ids"}
            or type(row["page_ids"]) is not list
        ):
            raise ValueError()
        bindings.append(SlidesPresentationBinding(row["presentation_id"], tuple(row["page_ids"])))
    selected = admitted_presentations(tuple(bindings))
    if type(token) is not str or not 1 <= len(token) <= 4096 or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or not 0 < expiry <= 253402300799:
        raise ValueError()
    return {
        "subject": subject,
        "scopes": sorted(SCOPES),
        "presentations": [
            {"presentation_id": identifier, "page_ids": sorted(selected[identifier])}
            for identifier in sorted(selected)
        ],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return GoogleSlidesGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(
            SlidesPresentationBinding(row["presentation_id"], tuple(row["page_ids"]))
            for row in fields["presentations"]
        ),
        fields["access_token"],
        fields["expires_at"],
    )


class GoogleSlidesConnectionStore(ExternalReadGrantStore):
    """Trusted host publication after separate exact identity/consent/page review."""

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

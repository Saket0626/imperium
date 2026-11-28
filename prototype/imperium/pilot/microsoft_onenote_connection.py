"""Independent protected OneNote grant; never stores fetched note metadata."""

import math
from .external_read_connection import ExternalReadGrantStore
from .microsoft_onenote_provider import (
    NAMESPACE,
    SCOPES,
    MAX_TOKEN,
    OneNoteGrant,
    SectionBinding,
    admitted_targets,
    principal_id,
    _TOKEN,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "tenant_id",
        "scopes",
        "notebooks",
        "sections",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, tenant, scopes, notebooks, rows, token, expiry = (
        fields[key]
        for key in ("subject", "tenant_id", "scopes", "notebooks", "sections", "access_token", "expires_at")
    )
    subject, tenant = principal_id(subject), principal_id(tenant)
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if (
        type(notebooks) is not list
        or type(rows) is not list
        or any(type(row) is not dict or set(row) != {"notebook_id", "section_id"} for row in rows)
    ):
        raise ValueError()
    selected, bindings = admitted_targets(
        tuple(notebooks), tuple(SectionBinding(row["notebook_id"], row["section_id"]) for row in rows)
    )
    if type(token) is not str or not 8 <= len(token) <= MAX_TOKEN or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not 0 < expiry <= 253402300799 or not math.isfinite(expiry):
        raise ValueError()
    return {
        "subject": subject,
        "tenant_id": tenant,
        "scopes": sorted(SCOPES),
        "notebooks": sorted(selected),
        "sections": [
            {"section_id": section, "notebook_id": notebook} for section, notebook in sorted(bindings.items())
        ],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return OneNoteGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["tenant_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["notebooks"]),
        tuple(SectionBinding(row["notebook_id"], row["section_id"]) for row in fields["sections"]),
        fields["access_token"],
        fields["expires_at"],
    )


class OneNoteConnectionStore(ExternalReadGrantStore):
    """Trusted host publication only; no OAuth setup or manual token entry."""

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

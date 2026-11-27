"""Independent, encrypted, CAS-protected Notion read grant lifecycle.

Publication is host-only. The setup flow must establish the exact bot,
workspace, read-only connection capability and selected page IDs; this
module neither acquires/refreshes tokens nor discovers pages.
"""

import math

from .external_read_connection import ExternalReadGrantStore
from .notion_provider import NotionGrant, NAMESPACE, SCOPES, _pages, _TOKEN, page_id


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "workspace_id",
        "scopes",
        "page_ids",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject = page_id(fields["subject"])
    workspace = page_id(fields["workspace_id"])
    scopes = fields["scopes"]
    if type(scopes) is not list or len(scopes) != 1 or frozenset(scopes) != SCOPES:
        raise ValueError()
    raw_pages = fields["page_ids"]
    if type(raw_pages) is not list:
        raise ValueError()
    pages = tuple(sorted(page_id(item) for item in raw_pages))
    _pages(pages)
    token, expiry = fields["access_token"], fields["expires_at"]
    if type(token) is not str or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= 0:
        raise ValueError()
    return {
        "subject": subject,
        "workspace_id": workspace,
        "scopes": sorted(SCOPES),
        "page_ids": list(pages),
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return NotionGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        fields["workspace_id"],
        tuple(fields["page_ids"]),
        fields["access_token"],
        fields["expires_at"],
    )


class NotionConnectionStore(ExternalReadGrantStore):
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

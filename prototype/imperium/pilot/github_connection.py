"""Encrypted, independent lifecycle for host-verified GitHub read grants.

No GitHub token acquisition, user/organization discovery, consent, token
introspection or remote revocation happens here. A trusted setup flow must
establish the provider identity, actual fine-grained repository read
permissions, selected exact repository IDs and expiry before publishing.
"""

import math

from .external_read_connection import ExternalReadGrantStore
from .github_provider import (
    GitHubGrant,
    MAX_REPOSITORIES,
    METADATA_READ,
    NAMESPACE,
    RepositoryBinding,
    SCOPES,
    _bindings,
    _id,
    _subject,
    _TOKEN,
    repository_name,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "scopes",
        "repositories",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, scopes, repositories, token, expiry = (
        fields[name] for name in ("subject", "scopes", "repositories", "access_token", "expires_at")
    )
    if not _subject(subject):
        raise ValueError()
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(set(scopes))
    ):
        raise ValueError()
    granted = frozenset(scopes)
    if METADATA_READ not in granted or not granted <= SCOPES:
        raise ValueError()
    if type(repositories) is not list or not 1 <= len(repositories) <= MAX_REPOSITORIES:
        raise ValueError()
    rows = []
    for item in repositories:
        if type(item) is not dict or set(item) != {"full_name", "id"}:
            raise ValueError()
        rows.append(RepositoryBinding(repository_name(item["full_name"]), _id(item["id"])))
    bindings = tuple(sorted(rows, key=lambda row: row.full_name))
    _bindings(bindings)
    if type(token) is not str or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= 0:
        raise ValueError()
    return {
        "subject": subject,
        "scopes": sorted(granted),
        "repositories": [{"full_name": row.full_name, "id": row.repository_id} for row in bindings],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return GitHubGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(RepositoryBinding(item["full_name"], item["id"]) for item in fields["repositories"]),
        fields["access_token"],
        fields["expires_at"],
    )


class GitHubConnectionStore(ExternalReadGrantStore):
    """Same protected CAS lifecycle, but independent provider/key/namespace."""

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

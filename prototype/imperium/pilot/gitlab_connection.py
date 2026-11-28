"""Independent protected GitLab.com delegated read grant."""

import math
from .external_read_connection import ExternalReadGrantStore
from .gitlab_provider import (
    NAMESPACE,
    SCOPES,
    MAX_TOKEN,
    MAX_ACCESS_SECONDS,
    GitLabGrant,
    ProjectBinding,
    admitted_projects,
    subject_gid,
    client_uid,
    _TOKEN,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "client_id",
        "scopes",
        "projects",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, client, scopes, rows, token, expiry = (
        fields[k] for k in ("subject", "client_id", "scopes", "projects", "access_token", "expires_at")
    )
    subject, client = subject_gid(subject), client_uid(client)
    if type(scopes) is not list or scopes != ["read_api"]:
        raise ValueError()
    if type(rows) is not list or any(
        type(row) is not dict or set(row) != {"full_path", "project_id"} for row in rows
    ):
        raise ValueError()
    selected = admitted_projects(tuple(ProjectBinding(row["full_path"], row["project_id"]) for row in rows))
    if type(token) is not str or not 8 <= len(token) <= MAX_TOKEN or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not 0 < expiry <= 253402300799 or not math.isfinite(expiry):
        raise ValueError()
    return {
        "subject": subject,
        "client_id": client,
        "scopes": sorted(SCOPES),
        "projects": [
            {"full_path": path, "project_id": identifier} for path, identifier in sorted(selected.items())
        ],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return GitLabGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["client_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(ProjectBinding(row["full_path"], row["project_id"]) for row in fields["projects"]),
        fields["access_token"],
        fields["expires_at"],
    )


class GitLabConnectionStore(ExternalReadGrantStore):
    """Trusted host publication only after separate verified user OAuth consent."""

    def __init__(self, directory, key, *, current_epoch, on_change, clock=None):
        def validate(fields):
            canonical = _validate(fields)
            if canonical["expires_at"] > self._now() + MAX_ACCESS_SECONDS:
                raise ValueError()
            return canonical

        super().__init__(
            directory,
            key,
            namespace=NAMESPACE,
            validate_credentials=validate,
            materialize=_materialize,
            current_epoch=current_epoch,
            on_change=on_change,
            **({"clock": clock} if clock is not None else {}),
        )

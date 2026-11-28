"""Independent protected Trello non-Power-Up delegated read grant."""

import math
from .external_read_connection import ExternalReadGrantStore
from .trello_provider import (
    NAMESPACE,
    SCOPES,
    MAX_TOKEN,
    MAX_ACCESS_SECONDS,
    TrelloGrant,
    CardBinding,
    admitted_targets,
    trello_id,
    _TOKEN,
)


def _validate(fields):
    if type(fields) is not dict or set(fields) != {
        "subject",
        "workspace_id",
        "scopes",
        "boards",
        "cards",
        "access_token",
        "expires_at",
    }:
        raise ValueError()
    subject, workspace, scopes, boards, rows, token, expiry = (
        fields[key]
        for key in ("subject", "workspace_id", "scopes", "boards", "cards", "access_token", "expires_at")
    )
    subject, workspace = trello_id(subject), trello_id(workspace)
    if (
        type(scopes) is not list
        or any(type(scope) is not str for scope in scopes)
        or len(scopes) != len(SCOPES)
        or frozenset(scopes) != SCOPES
    ):
        raise ValueError()
    if (
        type(boards) is not list
        or type(rows) is not list
        or any(type(row) is not dict or set(row) != {"board_id", "card_id", "list_id"} for row in rows)
    ):
        raise ValueError()
    selected, bindings = admitted_targets(
        tuple(boards), tuple(CardBinding(row["board_id"], row["card_id"], row["list_id"]) for row in rows)
    )
    if type(token) is not str or not 8 <= len(token) <= MAX_TOKEN or not _TOKEN.fullmatch(token):
        raise ValueError()
    if type(expiry) not in (int, float) or not 0 < expiry <= 253402300799 or not math.isfinite(expiry):
        raise ValueError()
    return {
        "subject": subject,
        "workspace_id": workspace,
        "scopes": sorted(SCOPES),
        "boards": sorted(selected),
        "cards": [
            {"board_id": row.board_id, "card_id": row.card_id, "list_id": row.list_id}
            for _, row in sorted(bindings.items())
        ],
        "access_token": token,
        "expires_at": expiry,
    }


def _materialize(account, revision, epoch, fields):
    return TrelloGrant(
        NAMESPACE,
        account,
        fields["subject"],
        fields["workspace_id"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["boards"]),
        tuple(CardBinding(row["board_id"], row["card_id"], row["list_id"]) for row in fields["cards"]),
        fields["access_token"],
        fields["expires_at"],
    )


class TrelloConnectionStore(ExternalReadGrantStore):
    """Trusted host publication only after independent verified consent; no token entry path."""

    def __init__(self, directory, key, *, current_epoch, on_change, clock=None):
        def validate(fields):
            result = _validate(fields)
            # Enforce the finite one-hour online consent boundary at publication,
            # not merely when the connector next happens to execute.
            if result["expires_at"] > self._now() + MAX_ACCESS_SECONDS:
                raise ValueError()
            return result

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

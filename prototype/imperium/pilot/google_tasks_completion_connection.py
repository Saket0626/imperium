"""Separate protected completion-only host admission; no create or date-correction grant reuse."""

from .external_read_connection import ExternalReadGrantStore
from .google_tasks_create_connection import _validate
from .google_tasks_completion_provider import NAMESPACE, CompletionGrant


def _materialize(account, revision, epoch, fields):
    return CompletionGrant(
        NAMESPACE,
        account,
        fields["subject"],
        revision,
        epoch,
        frozenset(fields["scopes"]),
        tuple(fields["tasklist_ids"]),
        fields["access_token"],
        fields["expires_at"],
    )


class GoogleTasksCompletionConnectionStore(ExternalReadGrantStore):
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

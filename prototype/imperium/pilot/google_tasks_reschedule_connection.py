"""Separate protected reschedule-only host admission; no create grant reuse."""

from .external_read_connection import ExternalReadGrantStore
from .google_tasks_create_connection import _validate
from .google_tasks_reschedule_provider import NAMESPACE, GoogleTasksRescheduleGrant


def _materialize(account, revision, epoch, fields):
    return GoogleTasksRescheduleGrant(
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


class GoogleTasksRescheduleConnectionStore(ExternalReadGrantStore):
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

"""Read-only synthetic booking-task history consistency; no action authority.

No grant/source validation or cross-store provider agreement is established.
Caller owns independently trusted pins, fresh query-only snapshots, state lease,
flock, filesystem checks and cleanup. Unknown outcomes remain unknown history.
"""
import json

from imperium.broker import Broker, digest
from imperium.runtime import RuntimeFault
from tools.state_rows import require_row_shape, _rows
from tools.state_provider_receipts import _uuid, _unique, _nonfinite


_REASONS = frozenset(('restore-unconfirmed','revoked','expired','grant-denied',
                      'stale-generation','intent-mismatch'))


def _json(raw):
    if type(raw) is not str or not 1 <= len(raw.encode('utf-8')) <= 2048:
        raise ValueError()
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=_nonfinite)


def require_task_history(db, expected_schema_sha256):
    """Check <=1000 task rows; return only counts, never receipts or intents.

    Parsed intent/hash and closed historical outcome/issued/generation/receipt
    relationships are checked. No current clock, grant generation, task-store or
    provider epoch agreement is inferred. A prepared task may reference an
    absent or invalid grant: prepare itself does not require admission authority.
    """
    try:
        shape = require_row_shape(db, expected_schema_sha256, 'tasks')
        count = shape['counts'].get('tasks')
        if type(count) is not int or not 0 <= count <= 1000:
            raise ValueError()
        issued_count = receipt_count = 0
        for identifier,raw,intent_hash,generation,desired,outcome,issued,receipt,epoch in _rows(db,
                'SELECT id,intent,intent_hash,generation,desired,outcome,issued,receipt,provider_epoch FROM main.tasks'):
            _uuid(identifier); _uuid(epoch)
            intent = Broker._intent(_json(raw))
            if digest(intent) != intent_hash or desired not in ('running','revoked'):
                raise ValueError()
            if type(issued) is not int or issued not in (0,1):
                raise ValueError()
            if outcome == 'prepared':
                if generation is not None or issued != 0 or receipt is not None:
                    raise ValueError()
            else:
                if type(generation) is not int or not 1 <= generation <= 9223372036854775807:
                    raise ValueError()
                if outcome == 'admitted' or outcome in {
                        'pre-issue-rejected:'+reason for reason in _REASONS | {'provider-epoch-unconfirmed'}}:
                    if issued != 0 or receipt is not None:
                        raise ValueError()
                elif outcome == 'unknown-commit' or outcome in {'not-dispatched:'+reason for reason in _REASONS}:
                    if issued != 1 or receipt is not None:
                        raise ValueError()
                elif outcome in ('committed-witness','unknown-current-provider'):
                    witness = _json(receipt)
                    if (issued != 1 or type(witness) is not dict or set(witness) != {
                            'operation','intent_hash','provider_epoch','adapter','receipt_id'}
                            or witness['operation'] != identifier or witness['intent_hash'] != intent_hash
                            or witness['provider_epoch'] != epoch or witness['adapter'] != 'simulated'):
                        raise ValueError()
                    _uuid(witness['receipt_id']); receipt_count += 1
                else:
                    raise ValueError()
            issued_count += issued
        return dict(profile='imperium-retained-synthetic-task-history-v1',
                    retained_count=count, issued_count=issued_count, receipt_count=receipt_count,
                    task_history_consistency_validated=True, semantic_rows_validated=False,
                    current_confirmation=False, consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-task-history-unavailable') from None

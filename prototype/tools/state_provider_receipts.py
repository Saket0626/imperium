"""Read-only synthetic provider receipt consistency prerequisite.

Caller supplies an independently trusted schema pin, fresh query-only snapshot,
lease/flock and filesystem checks. No task cross-check, provider authentication,
current confirmation, recovery clearing, adoption or action authority follows.
Historical epochs remain history; no receipt is deleted, replayed or renewed.
"""
import json
import re
import uuid

from imperium.runtime import RuntimeFault
from tools.state_rows import require_row_shape, _rows


def _uuid(value):
    if type(value) is not str or str(uuid.UUID(value)) != value:
        raise ValueError()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _nonfinite(value):
    raise ValueError()


def require_provider_receipts(db, expected_schema_sha256):
    """Check <=1000 stored effects, never infer current task/provider agreement.

    At most2048 UTF-8 bytes per closed receipt; canonical UUID identities and
    lowercase SHA256 bind its operation/hash to the same effect row. A receipt's
    provider epoch may differ from current meta: restored/replaced provider
    history is retained, not silently upgraded to a current confirmation.
    """
    try:
        shape = require_row_shape(db, expected_schema_sha256, 'provider')
        count = shape['counts'].get('effects')
        if type(count) is not int or not 0 <= count <= 1000:
            raise ValueError()
        # All generic byte/type limits and the narrower row count precede this.
        for operation, intent_hash, raw in _rows(db,
                'SELECT operation,intent_hash,receipt FROM main.effects'):
            _uuid(operation)
            if (type(intent_hash) is not str or re.fullmatch('[0-9a-f]{64}', intent_hash) is None
                    or type(raw) is not str or not 1 <= len(raw.encode('utf-8')) <= 2048):
                raise ValueError()
            receipt = json.loads(raw, object_pairs_hook=_unique, parse_constant=_nonfinite)
            if (type(receipt) is not dict or set(receipt) != {
                    'operation','intent_hash','provider_epoch','adapter','receipt_id'}
                    or receipt['operation'] != operation or receipt['intent_hash'] != intent_hash
                    or receipt['adapter'] != 'simulated'):
                raise ValueError()
            _uuid(receipt['provider_epoch']); _uuid(receipt['receipt_id'])
        return dict(profile='imperium-retained-simulated-receipt-semantics-v1',
                    retained_count=count, provider_receipt_semantics_validated=True,
                    semantic_rows_validated=False, current_confirmation=False,
                    consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-provider-receipts-unavailable') from None

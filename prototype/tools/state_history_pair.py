"""Read-only links between retained synthetic task and provider histories.

Missing counterparts can result from independent restores and remain unconfirmed
history. Conflicting present counterparts refuse unchanged. This is neither
provider authenticity/current confirmation nor general retained-state adoption.
"""
import json

from imperium.runtime import RuntimeFault
from tools.state_compatibility import require_store_pair
from tools.state_task_history import require_task_history
from tools.state_provider_receipts import require_provider_receipts
from tools.state_rows import _rows


def require_history_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256):
    """Trusted pair/schema/scalar gates FIRST, then <=1000 rows per history.

    Caller owns both fresh query-only snapshots and lease/flock/filesystem duties.
    No writes or reconciliation; absent task/effect rows are reported only as
    counts, never manufactured. Stored outcomes and receipts stay unchanged.
    Grants, sources and other tables are NOT semantically checked here.
    """
    try:
        pair = require_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256)
        task_result = require_task_history(tasks, pair['tasks']['schema_sha256'])
        provider_result = require_provider_receipts(provider, pair['provider']['schema_sha256'])
        # Individual closed JSON/type/row limits precede these bounded reads.
        task_rows = {identifier:(intent_hash,issued,receipt,epoch,outcome) for identifier,intent_hash,issued,receipt,epoch,outcome in _rows(tasks,
            'SELECT id,intent_hash,issued,receipt,provider_epoch,outcome FROM main.tasks')}
        effects = {operation:(intent_hash,json.loads(receipt)) for operation,intent_hash,receipt in _rows(provider,
            'SELECT operation,intent_hash,receipt FROM main.effects')}
        matched = pending = orphan = missing = 0
        for operation,(intent_hash,witness) in effects.items():
            task = task_rows.get(operation)
            if task is None:
                orphan += 1
                continue
            task_hash,issued,receipt,epoch,outcome = task
            if (issued != 1 or intent_hash != task_hash or witness['provider_epoch'] != epoch
                    or (receipt is None and outcome != 'unknown-commit')):
                raise ValueError()
            if receipt is not None and json.loads(receipt) != witness:
                raise ValueError()
            matched += 1
            if receipt is None:
                pending += 1
        for operation,(_,issued,receipt,_,_) in task_rows.items():
            if receipt is not None and operation not in effects:
                missing += 1
        return dict(profile='imperium-retained-synthetic-history-links-v1',
                    task_count=task_result['retained_count'], effect_count=provider_result['retained_count'],
                    matched_effect_count=matched, pending_task_witness_count=pending,
                    orphan_effect_count=orphan, missing_effect_receipt_count=missing,
                    present_history_links_consistent=True, semantic_rows_validated=False,
                    current_confirmation=False, consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-history-pair-unavailable') from None

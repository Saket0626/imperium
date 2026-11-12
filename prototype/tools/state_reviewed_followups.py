"""Read-only consistency checks for retained response and reminder records."""
from imperium.reviewed_obligations import ReviewedObligations, _resolution_timestamp
from imperium.runtime import RuntimeFault
from tools.state_obligation_contexts import require_obligation_contexts
from tools.state_obligation_rows import _json
from tools.state_rows import _rows


def require_reviewed_followups(db, expected_schema_sha256):
    """Check bindings to reviewed rows under a caller-pinned schema and snapshot."""
    try:
        require_obligation_contexts(db, expected_schema_sha256)
        tables = {name for name, in _rows(db, "SELECT name FROM main.sqlite_master WHERE type='table'")}
        reviews = {}
        if 'reviewed_obligations' in tables:
            for identity, digest, generation, epoch, human, forgotten in _rows(db, """
                    SELECT id,sha256,generation,store_epoch,human,forgotten FROM main.reviewed_obligations"""):
                reviews[identity] = ((digest, generation, epoch), _json(human, 8192), forgotten)
        resolved = set()
        counts = {}
        for table, columns in (
                ('reviewed_response_resolutions', 'resolved_at'),
                ('reviewed_followups', 'day,zone')):
            counts[table] = 0
            if table not in tables:
                continue
            count, = _rows(db, 'SELECT count(*) FROM main.' + table)[0]
            if not 0 <= count <= len(reviews):
                raise ValueError()
            counts[table] = count
            for identity, digest, generation, epoch, *value in _rows(db,
                    'SELECT review_id,source_sha256,generation,store_epoch,' + columns + ' FROM main.' + table):
                binding, human, forgotten = reviews[identity]
                if ((digest, generation, epoch) != binding or type(generation) is not int or
                        human['role'] != 'response-awaited' or human['state'] not in ('open', 'blocked')):
                    raise ValueError()
                if table == 'reviewed_response_resolutions':
                    _resolution_timestamp(*value)
                    resolved.add(identity)
                else:
                    if identity in resolved or forgotten or human['applicability'] != 'applicable':
                        raise ValueError()
                    ReviewedObligations._followup_date(*value)
        return dict(resolution_count=counts['reviewed_response_resolutions'],
                    reminder_count=counts['reviewed_followups'], consent_renewed=False, ready_to_start=False)
    except Exception:
        raise RuntimeFault('state-reviewed-followups-unavailable') from None

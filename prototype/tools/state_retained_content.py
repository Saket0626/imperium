"""Read-only base grant, synthetic-memory and raw-source row consistency.

No acquisition/selected-upload/Canvas provenance, content interpretation, current
grant eligibility or authority follows. Old grant generations and excluded rows
remain history. Caller owns trusted schema, snapshots, lease/flock and filesystem.
"""
import hashlib

from imperium.runtime import RuntimeFault
from tools.state_rows import require_row_shape, _rows


_CAPABILITIES = frozenset(('booking-fixture','memory-fixture','source-fixture','profile-fixture',
                          'selected-text','selected-calendar','selected-gmail-message',
                          'selected-canvas-assignment','selected-canvas-courses','selected-canvas-roster','canvas-api-read','canvas-api-source','canvas-assignment-tutoring'))


def _text(value, limit):
    if type(value) is not str or not 1 <= len(value) <= limit:
        raise ValueError()
    value.encode('utf-8')


def _generation(value):
    if type(value) is not int or not 1 <= value <= 9223372036854775807:
        raise ValueError()


def require_retained_content(db, expected_schema_sha256, *, canvas_retention=False):
    """<=1000 rows each in grants/memory/sources, after scalar/schema gates.

    Uses original character bounds for identities and exact byte bounds for
    content. No normalization, text output, grant/source join, write or reuse.
    Source acquisitions and every other table's semantics remain unchecked.
    """
    try:
        shape = require_row_shape(db, expected_schema_sha256, 'tasks')
        counts = shape['counts']
        if any(type(counts.get(table)) is not int or not 0 <= counts[table] <= 1000
               for table in ('grants','memory','sources')):
            raise ValueError()
        for identifier,generation,active,capability in _rows(db,
                'SELECT id,generation,active,capability FROM main.grants'):
            _text(identifier,80); _generation(generation)
            recognized = capability in _CAPABILITIES or (
                canvas_retention and capability == 'canvas-assignment-local-planning-retention')
            if type(active) is not int or active not in (0,1) or not recognized:
                raise ValueError()
        for identifier,value,grant_id,generation,forgotten in _rows(db,
                'SELECT id,value,grant_id,generation,forgotten FROM main.memory'):
            _text(identifier,80); _text(grant_id,80); _generation(generation)
            if (type(value) is not str or len(value.encode('utf-8')) > 4096
                    or type(forgotten) is not int or forgotten not in (0,1)):
                raise ValueError()
        for identifier,content,revision,digest,grant_id,generation in _rows(db,
                'SELECT id,content,revision,sha256,grant_id,generation FROM main.sources'):
            _text(identifier,120); _text(revision,120); _text(grant_id,80); _generation(generation)
            if (type(content) is not bytes or len(content) > 65536
                    or hashlib.sha256(content).hexdigest() != digest):
                raise ValueError()
        return dict(profile='imperium-base-retained-content-semantics-v1',
                    grant_count=counts['grants'], memory_count=counts['memory'], source_count=counts['sources'],
                    base_content_consistency_validated=True, semantic_rows_validated=False,
                    provenance_validated=False, consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-retained-content-unavailable') from None

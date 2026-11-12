"""Closed retained-state policy for planning from explicitly selected sources."""
from imperium.runtime import RuntimeFault
from tools.state_acquisition_profiles import require_acquisition_profiles
from tools.state_compatibility import require_store_pair
from tools.state_preferences import require_preferences
from tools.state_reviewed_decisions import require_reviewed_decisions
from tools.state_rows import _rows
from tools.state_selected_history import _KINDS


_ALLOWED = frozenset((
    'meta', 'sources', 'source_acquisitions', 'grants', 'reviewed_obligations',
    'reviewed_projection_context', 'reviewed_canvas_context', 'reviewed_response_resolutions',
    'reviewed_followups', 'reviewed_decisions', 'local_user_statements', 'local_user_supersessions',
    'local_planning_preferences',
)) | frozenset(table for _, table, _, _, _, _ in _KINDS)


def require_reviewed_planning_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256):
    """Check a caller-pinned pair without changing recovery, grants, or startup state."""
    try:
        pair = require_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256)
        counts = pair['tasks']['shape']['counts']
        if (any(count for table, count in counts.items() if table not in _ALLOWED) or
                any(count for table, count in pair['provider']['shape']['counts'].items() if table != 'meta') or
                _rows(tasks, "SELECT value FROM main.meta WHERE key='recovery_required'") != [('0',)]):
            raise ValueError()
        schema = pair['tasks']['schema_sha256']
        acquisition = require_acquisition_profiles(tasks, schema)
        if (acquisition['selected_count'] != counts['sources'] or
                counts['source_acquisitions'] != counts['sources']):
            raise ValueError()
        grants = {}
        for _, table, _, _, capability, _ in _KINDS:
            if table in counts:
                for (grant,) in _rows(tasks, 'SELECT grant_id FROM main.' + table):
                    if grant in grants:
                        raise ValueError()
                    grants[grant] = capability
        for grant, generation, active, capability in _rows(tasks,
                'SELECT id,generation,active,capability FROM main.grants'):
            if (grants.pop(grant, None) != capability or
                    (generation != 1 if active else generation < 2)):
                raise ValueError()
        if grants:
            raise ValueError()
        reviewed = require_reviewed_decisions(tasks, schema)
        if counts.get('reviewed_obligations') and _rows(tasks, """
                SELECT 1 FROM main.reviewed_obligations AS r
                LEFT JOIN main.sources AS s ON r.source_id=s.id AND r.sha256=s.sha256
                    AND r.revision=s.revision AND r.generation=s.generation AND r.grant_id=s.grant_id
                WHERE s.id IS NULL LIMIT 1"""):
            raise ValueError()
        preferences = require_preferences(tasks, schema)
        return dict(reviewed, profile='imperium-reviewed-planning-retained-policy-v1',
                    reviewed_count=counts.get('reviewed_obligations', 0),
                    selected_source_count=acquisition['selected_count'],
                    preference_count=preferences['retained_count'])
    except Exception:
        raise RuntimeFault('state-reviewed-planning-unavailable') from None

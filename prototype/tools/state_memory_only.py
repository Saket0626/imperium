"""Closed retained-data policy for local notes/windows ONLY; no adoption route.

This deliberately refuses all populated sources, grants, tasks and provider
outcomes rather than interpreting or deleting them. Caller must still hold both
snapshots, state lease and broker flock through any separately reviewed action.
No mutation, quarantine, recovery clearing or fresh consent occurs here.
"""
from imperium.runtime import RuntimeFault
from tools.state_compatibility import require_store_pair
from tools.state_preferences import require_preferences
from tools.state_local_notes import _rows


_ALLOWED = frozenset(('local_user_statements', 'local_user_supersessions',
                      'local_planning_preferences'))


def require_memory_only_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256):
    """Caller-pinned pair gate, then closed populated-table policy and semantics.

    Empty reviewed lazy tables are allowed. All retained non-meta provider rows
    and every task table outside the three listed names must be empty. No claim
    of general semantic validation, authenticated history, reuse or readiness.
    """
    try:
        pair = require_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256)
        if _rows(tasks, "SELECT value FROM main.meta WHERE key='recovery_required'") != [('0',)]:
            raise ValueError()
        for table,count in pair['tasks']['shape']['counts'].items():
            if table != 'meta' and table not in _ALLOWED and count:
                raise ValueError()
        if any(count for table,count in pair['provider']['shape']['counts'].items() if table != 'meta'):
            raise ValueError()
        preferences = require_preferences(tasks, pair['tasks']['schema_sha256'])
        counts = pair['tasks']['shape']['counts']
        return dict(profile='imperium-memory-only-retained-policy-v1',
                    local_note_count=counts.get('local_user_statements',0),
                    replacement_count=counts.get('local_user_supersessions',0),
                    preference_count=preferences['retained_count'],
                    memory_only_policy_validated=True, semantic_rows_validated=False,
                    recovery_required=False, consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-memory-only-unavailable') from None

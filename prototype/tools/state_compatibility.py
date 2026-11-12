"""Exact caller-trusted schema catalog + scalar-shape pair inspection candidate.

No path opening, settings, writes, commit, migration or authority renewal. Caller
owns both query-only transactions, lease/filesystem checks and independently
reviewed catalog/input hashes. Results are not semantic integrity, cross-database
atomicity, provider provenance, consent or permission to adopt/start retained state.
"""
import hashlib
import hmac
import json
import re

from imperium.runtime import RuntimeFault
from tools.state_schema import PROFILE, schema_digest
from tools.state_rows import require_row_shape

CATALOG_PROFILE = 'imperium-built-schema-catalog-v1'
# Fixed caller-pinned catalog bounds; never populated from retained state.
MAX_CATALOG_BYTES = 65536
MAX_TASK_SCHEMAS = 1024


def _sha(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def require_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256):
    """Caller supplies trusted expectations; never learn pins from retained state.

    Each connection's existing snapshot stays open and unchanged. The input
    binding identifies reviewed build inputs, not a running process or OS identity.
    Missing, legacy, foreign or unlisted profiles refuse without content output.
    """
    return _require_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256,
                               canvas_retention=False)


def require_canvas_retention_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256):
    """Require the exact Canvas retention extension over a pinned task schema."""
    return _require_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256,
                               canvas_retention=True)


def _require_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256, *, canvas_retention):
    try:
        if (tasks is provider or type(catalog_bytes) is not bytes
                or not 1 <= len(catalog_bytes) <= MAX_CATALOG_BYTES
                or not _sha(catalog_sha256) or not _sha(inputs_sha256)
                or not hmac.compare_digest(hashlib.sha256(catalog_bytes).hexdigest(), catalog_sha256)):
            raise ValueError()
        catalog = json.loads(catalog_bytes.decode('utf-8'), object_pairs_hook=_unique)
        if (type(catalog) is not dict or set(catalog) != {'profile','schema_profile','inputs_sha256','tasks','provider'}
                or catalog['profile'] != CATALOG_PROFILE or catalog['schema_profile'] != PROFILE
                or not _sha(catalog['inputs_sha256'])
                or not hmac.compare_digest(catalog['inputs_sha256'], inputs_sha256)
                or type(catalog['tasks']) is not list or not 1 <= len(catalog['tasks']) <= MAX_TASK_SCHEMAS
                or not all(_sha(value) for value in catalog['tasks'])
                or catalog['tasks'] != sorted(set(catalog['tasks'])) or not _sha(catalog['provider'])):
            raise ValueError()
        # Freeze the independently pinned expectations before querying either DB.
        allowed, expected_provider = tuple(catalog['tasks']), catalog['provider']
        task_sha = schema_digest(tasks)
        base_sha = schema_digest(tasks, without_assignment_retention=True) if canvas_retention else task_sha
        provider_sha = schema_digest(provider)
        if base_sha not in allowed or not hmac.compare_digest(provider_sha, expected_provider):
            raise ValueError()
        task_shape = require_row_shape(tasks, task_sha, 'tasks')
        provider_shape = require_row_shape(provider, provider_sha, 'provider')
        task_state = dict(schema_sha256=task_sha, shape=task_shape)
        if canvas_retention:
            task_state['base_schema_sha256'] = base_sha
        return dict(profile='imperium-state-pair-compatibility-v1',
                    inputs_sha256=inputs_sha256, catalog_sha256=catalog_sha256,
                    tasks=task_state,
                    provider=dict(schema_sha256=provider_sha, shape=provider_shape),
                    semantic_rows_validated=False, consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-pair-incompatible-or-unavailable') from None

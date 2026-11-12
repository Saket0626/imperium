"""Read-only retained Canvas permit/API-source consistency, not current access.

No clock, grant eligibility, credential, client, network or account lookup. Old
permits and API responses remain unverified history. Other acquisitions and
tables are not covered; this is not a populated-state adoption policy.
"""
from contextlib import closing
import json
import re

from imperium.runtime import RuntimeFault
from imperium.canvas_read import _origin, _path
from imperium.canvas_assignment import _identity
from imperium.canvas_instructors import _load, _id
from imperium.canvas_account_sources import PROFILE, _META, _TUTOR_PREFIX, _tutoring_permit
from tools.state_retained_content import require_retained_content
from tools.state_provider_receipts import _uuid, _unique, _nonfinite
from tools.state_rows import _rows


def _json(raw):
    if type(raw) is not str or not 1 <= len(raw.encode('utf-8')) <= 8192:
        raise ValueError()
    return json.loads(raw,object_pairs_hook=_unique,parse_constant=_nonfinite)


def _request(operation,path):
    course = None
    if operation != 'courses':
        if type(path) is not str:
            raise ValueError()
        match = re.match(r'/api/v1/courses/([0-9]+)',path)
        if match is None:
            raise ValueError()
        course = match.group(1)
    if _path(operation,course) != path:
        raise ValueError()
    return course


def _parent(identifier):
    if type(identifier) is not str or not identifier.startswith('canvas-api-read:'):
        raise ValueError()
    _uuid(identifier[len('canvas-api-read:'):])


def _permit_history(db):
    for table in ('canvas_api_permits','source_acquisitions'):
        if not 0 <= _rows(db,'SELECT count(*) FROM main.'+table)[0][0] <= 1000:
            raise ValueError()
    permits = 0
    for grant,origin,account,raw,expires,epoch in _rows(db,
            'SELECT grant_id,origin,account_id,requests,expires,store_epoch FROM main.canvas_api_permits'):
        _origin(origin); _uuid(epoch)
        if _identity(account)[0] != account or type(expires) is not int:
            raise ValueError()
        requests = _json(raw)
        if type(grant) is str and grant.startswith(_TUTOR_PREFIX):
            _uuid(grant[len(_TUTOR_PREFIX):])
            with closing(db.execute('SELECT capability FROM main.grants WHERE id=?', (grant,))) as cursor:
                binding = cursor.fetchall()
            if binding != [('canvas-assignment-tutoring',)]:
                raise ValueError()
            _tutoring_permit(requests)
            permits += 1
            continue
        _parent(grant)
        if type(requests) is not list or not 1 <= len(requests) <= 32:
            raise ValueError()
        seen = set()
        for request in requests:
            if type(request) is not dict or set(request) != {'operation','path'}:
                raise ValueError()
            _request(request['operation'],request['path'])
            key = (request['operation'],request['path'])
            if key in seen:raise ValueError()
            seen.add(key)
        permits += 1
    return permits


def _canvas_source(identifier, source, raw):
    if not identifier.startswith('canvas-api:'):
        raise ValueError()
    content,revision,digest,grant,generation = source
    identity = identifier[len('canvas-api:'):]; _uuid(identity)
    metadata = _json(raw)
    if (type(metadata) is not dict or set(metadata) != _META or metadata['profile'] != PROFILE
            or revision != PROFILE or grant != 'canvas-api-source:'+identity or generation != 1
            or metadata['source_id'] != identifier or metadata['sha256'] != digest
            or metadata['account_identity'] != 'configured-unverified'
            or type(metadata['parent_generation']) is not int or not 1 <= metadata['parent_generation'] <= 9223372036854775807
            or type(metadata['acquired_at']) is not int or metadata['acquired_at'] < 0):
        raise ValueError()
    _parent(metadata['parent_grant']); _uuid(metadata['store_epoch']); _origin(metadata['origin'])
    if _identity(metadata['account_id'])[0] != metadata['account_id']:
        raise ValueError()
    course = _request(metadata['operation'],metadata['request_path'])
    resource = _load(content,dict if metadata['operation']=='course' else list)
    if metadata['operation']=='course' and _id(resource,'id') != course:
        raise ValueError()


def require_canvas_history(db, expected_schema_sha256):
    """<=1000 permits/acquisitions after exact schema/scalar/base gates.

    Rechecks each permit's closed operation/path list, and each Canvas source's
    own closed acquisition/resource shape. It does NOT join old sources to the
    current permit, grant generation, expiry, epoch or clock; renewal can replace
    the permit while old sources remain. No parser output/content is returned.
    """
    try:
        require_retained_content(db,expected_schema_sha256)
        permits = _permit_history(db)
        acquisitions = dict(_rows(db,'SELECT source_id,metadata FROM main.source_acquisitions'))
        sources = dict((identifier,(content,revision,digest,grant,generation)) for identifier,content,revision,digest,grant,generation in _rows(db,
            'SELECT id,content,revision,sha256,grant_id,generation FROM main.sources'))
        count = 0
        # Canvas source identities are fixed by the writer; no other row is
        # silently treated as an API response based on an untrusted profile alone.
        for identifier,(content,revision,digest,grant,generation) in sources.items():
            if not identifier.startswith('canvas-api:'):continue
            _canvas_source(identifier,(content,revision,digest,grant,generation),acquisitions.get(identifier))
            count += 1
        return dict(profile='imperium-retained-canvas-history-v1',permit_count=permits,api_source_count=count,
                    canvas_history_consistency_validated=True,semantic_rows_validated=False,
                    provenance_validated=False,consent_renewed=False,ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-canvas-history-unavailable') from None


def require_canvas_assignment_retention_history(db, expected_base_schema_sha256):
    """Inspect an exact extension to a caller-pinned task-store schema.

    This verifies retained record shape and lineage under the caller's existing
    query-only snapshot. It does not restore an account, renew approval, expose
    assignment values, migrate the store, or approve product startup.
    """
    from imperium.canvas_account_sources import CanvasAssignmentRetention
    from tools.state_rows import require_row_shape
    from tools.state_schema import schema_digest

    try:
        if schema_digest(db, without_assignment_retention=True) != expected_base_schema_sha256:
            raise ValueError()
        schema = schema_digest(db)
        shape = require_row_shape(db, schema, 'tasks')
        count = shape['counts']['canvas_assignment_retention']
        if not 0 <= count <= 1000 or shape['counts']['grants'] > 1000:
            raise ValueError()
        with closing(db.execute('''SELECT count(*) FROM main.grants AS g
                LEFT JOIN main.canvas_assignment_retention AS r ON r.id=g.id
                WHERE g.capability=? AND r.id IS NULL''', (CanvasAssignmentRetention._CAPABILITY,))) as cursor:
            if cursor.fetchone()[0]:
                raise ValueError()
        records = _rows(db, '''SELECT r.id,r.epoch,r.account_binding,r.course_id,r.assignment_id,
            r.resource_sha256,r.title,r.due_state,r.due_at,r.preview_grant,
            r.planning_review_id,r.planning_review_json,r.planning_revision,
            g.active,g.generation,g.capability,p.requests,p.store_epoch,pg.capability
            FROM main.canvas_assignment_retention AS r
            LEFT JOIN main.grants AS g ON g.id=r.id
            LEFT JOIN main.canvas_api_permits AS p ON p.grant_id=r.preview_grant
            LEFT JOIN main.grants AS pg ON pg.id=r.preview_grant''')
        active_count = 0
        for row in records:
            record = dict(zip(('id','epoch','account_binding','course_id','assignment_id',
                               'resource_sha256','title','due_state','due_at','preview_grant'), row))
            review_id, review_json, revision = row[10:13]
            active, generation, capability, requests, preview_epoch, preview_capability = row[13:]
            _uuid(record['epoch'])
            if (not re.fullmatch(r'canvas-assignment-retention:[a-f0-9]{32}', record['id'])
                    or not re.fullmatch('[a-f0-9]{64}', record['account_binding'])
                    or not re.fullmatch('[a-f0-9]{64}', record['resource_sha256'])
                    or capability != CanvasAssignmentRetention._CAPABILITY
                    or preview_capability != 'canvas-assignment-tutoring'
                    or not record['preview_grant'].startswith(_TUTOR_PREFIX)
                    or record['epoch'] != preview_epoch
                    or active not in (0,1) or type(generation) is not int
                    or (active == 1 and generation != 1) or (active == 0 and generation < 2)):
                raise ValueError()
            _uuid(record['preview_grant'][len(_TUTOR_PREFIX):])
            permit = _json(requests)
            if (_tutoring_permit(permit) != _path('assignment', record['course_id'], record['assignment_id'])
                    or permit.get('planning_preview') != 'this-chat' or permit['attempt'] is None
                    or permit['course_id'] != record['course_id'] or permit['assignment_id'] != record['assignment_id']):
                raise ValueError()
            if active == 1 or record['title'] != '':
                CanvasAssignmentRetention._view(record)
            elif record['due_state'] != 'missing' or record['due_at'] is not None:
                raise ValueError()
            if (type(revision) is not int or revision < 0 or (revision == 0) != (review_id is None)
                    or (review_id is not None and not re.fullmatch('[a-f0-9]{32}', review_id))):
                raise ValueError()
            if review_json is not None:
                if not record['title']:
                    raise ValueError()
                CanvasAssignmentRetention._review_fields(record['title'], _json(review_json))
            active_count += active
        return dict(profile='imperium-canvas-assignment-retention-history-v1',
                    retained_count=count, active_grant_count=active_count, history_consistent=True,
                    account_verified=False, consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-canvas-assignment-retention-unavailable') from None


def require_canvas_retention_reopen_state(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256):
    """Validate only the bounded persisted Canvas and local notes restart state.

    The caller still owns the fresh leased snapshots and eventual launch choice.
    A valid store has no usable Canvas context until the exact account reconnects.
    """
    from imperium.canvas_account_sources import CanvasAssignmentRetention, CANVAS_RETENTION_SUPPORTED_TABLES
    from tools.state_compatibility import require_canvas_retention_pair
    from tools.state_preferences import require_preferences
    from tools.state_acquisition_profiles import require_acquisition_profiles
    from tools.state_obligation_contexts import require_obligation_contexts
    from tools.state_selected_history import _KINDS

    try:
        pair = require_canvas_retention_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256)
        counts = pair['tasks']['shape']['counts']
        if (any(count for table, count in counts.items() if table not in CANVAS_RETENTION_SUPPORTED_TABLES)
                or any(count for table, count in pair['provider']['shape']['counts'].items() if table != 'meta')
                or _rows(tasks, "SELECT value FROM main.meta WHERE key='recovery_required'") != [('0',)]):
            raise ValueError()
        history = require_canvas_assignment_retention_history(tasks, pair['tasks']['base_schema_sha256'])
        actual_schema = pair['tasks']['schema_sha256']
        acquisitions = require_acquisition_profiles(tasks, actual_schema, canvas_retention=True)
        require_obligation_contexts(tasks, actual_schema, canvas_retention=True)
        if (acquisitions['api_source_count'] or acquisitions['plain_source_count']
                or acquisitions['fixture_acquisition_count'] or acquisitions['selected_count'] != counts['sources']):
            raise ValueError()
        selected_grants = {}
        for _,table,_,_,capability,_ in _KINDS:
            if table in counts:
                for (grant_id,) in _rows(tasks, 'SELECT grant_id FROM main.' + table):
                    if grant_id in selected_grants:
                        raise ValueError()
                    selected_grants[grant_id] = capability
        for grant, active, generation, capability, permit in _rows(tasks, '''SELECT g.id,g.active,
                g.generation,g.capability,p.grant_id FROM main.grants AS g
                LEFT JOIN main.canvas_api_permits AS p ON p.grant_id=g.id'''):
            if capability == CanvasAssignmentRetention._CAPABILITY:
                continue  # Already paired and checked by the retained history validator.
            if grant in selected_grants:
                if (capability != selected_grants.pop(grant) or permit is not None
                        or active not in (0,1) or type(generation) is not int
                        or (active == 1 and generation != 1) or (active == 0 and generation < 2)):
                    raise ValueError()
                continue
            if (capability != 'canvas-assignment-tutoring' or grant != permit or not grant.startswith(_TUTOR_PREFIX)
                    or active not in (0,1) or type(generation) is not int
                    or (active == 1 and generation != 1) or (active == 0 and generation < 2)):
                raise ValueError()
        if selected_grants:
            raise ValueError()
        preferences = require_preferences(tasks, actual_schema)
        return dict(profile='imperium-canvas-retention-reopen-prerequisite-v1',
                    retained_count=history['retained_count'], local_note_count=counts.get('local_user_statements', 0),
                    preference_count=preferences['retained_count'], selected_source_count=acquisitions['selected_count'],
                    account_verified=False,
                    consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-canvas-retention-reopen-unavailable') from None

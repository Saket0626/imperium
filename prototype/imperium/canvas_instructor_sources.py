"""Join three CURRENT scoped acquisitions; no fetching or application routing.

Configured account/origin binding is host provenance, not remote identity proof.
No model, recipient binding, dates, writes, background work or source persistence.
Private component state is used under its L -> broker lock order; trusted host code.
"""
import threading
from .broker import database
from .canvas_account_sources import CanvasAccountSources, PROFILE as API_PROFILE, _json, _scope
from .canvas_assignment import _identity
from .canvas_instructors import canvas_instructor_claims
from .canvas_read import _path
from .runtime import RuntimeFault

PROFILE='canvas-current-instructor-evidence-v1'
_EVENT=type(threading.Event())
_OPERATIONS={'course':'course','enrollments':'teacher-enrollments','users':'teacher-users'}


def _key(snapshot):
    return (snapshot.source_id,snapshot.revision,snapshot.sha256,snapshot.generation,snapshot.store_epoch)


def _current_sources(session,course_id,ids,cancel):
    with session._lock,session.broker.ownership(),database(session.broker.task_path) as db:
        if session._closed or not session._active or cancel.is_set():raise ValueError('inactive')
        _scope(db,session._grant,session._generation,session._epoch)
        state=(session._grant,session._generation,session._epoch)
        snapshots,metadata={},{}
        for label,operation in _OPERATIONS.items():
            snapshot=session.broker._source_snapshot(db,ids[label])
            grant=db.execute('SELECT capability FROM grants WHERE id=?',(snapshot.grant_id,)).fetchone()
            if snapshot.revision!=API_PROFILE or grant[0]!='canvas-api-source':raise ValueError('profile')
            row=db.execute('SELECT metadata FROM source_acquisitions WHERE source_id=?',(snapshot.source_id,)).fetchone()
            meta=_json(row[0])
            if (meta['parent_grant']!=state[0] or meta['parent_generation']!=state[1]
                    or meta['store_epoch']!=state[2] or meta['origin']!=session.origin
                    or meta['account_id']!=session.account_id or meta['operation']!=operation
                    or meta['request_path']!=_path(operation,course_id)):
                raise ValueError('scope')
            snapshots[label],metadata[label]=snapshot,meta
        if cancel.is_set():raise ValueError('cancelled')
        return state,snapshots,metadata


def current_instructor_evidence(session,course_id,source_ids,cancel):
    """Only this session's three current scoped response sources; never fetch.

    Freshness means current local grant/store eligibility, not current remote
    enrollment, a complete roster or class-date applicability. Publication is a
    point-in-time check; later revocation cannot retract returned references.
    """
    failed=False;result=None
    try:
        if (type(session) is not CanvasAccountSources or type(cancel) is not _EVENT
                or type(source_ids) is not dict or set(source_ids)!=set(_OPERATIONS)
                or any(type(x) is not str or not 1<=len(x)<=120 for x in source_ids.values())
                or len(set(source_ids.values()))!=3):raise ValueError('shape')
        course=_identity(course_id)[0]
        state,before,metadata=_current_sources(session,course,source_ids,cancel)
        claims=canvas_instructor_claims(before['course'].content,before['enrollments'].content,before['users'].content)
        after_state,after,after_metadata=_current_sources(session,course,source_ids,cancel)
        if (state!=after_state or metadata!=after_metadata or
                any(_key(before[label])!=_key(after[label]) for label in _OPERATIONS)
                or cancel.is_set() or claims.get('status')!='canvas-instructor-claims'
                or claims['course_id']!=course):raise ValueError('stale or invalid')
        witnesses={label:dict(source_id=s.source_id,revision=s.revision,sha256=s.sha256,
            grant_generation=s.generation,store_epoch=s.store_epoch,acquisition=metadata[label])
            for label,s in before.items()}
        result=dict(status='current-canvas-instructor-evidence',profile=PROFILE,
            origin=session.origin,account_id=session.account_id,account_identity='configured-unverified',
            claims=claims,sources=witnesses,
            coverage='three current local acquisitions only; pagination and roster completeness unresolved',
            authority='current stored scoped claims, not authenticated remote identity or applicability',
            contact_verified=False,recipient_bound=False,send_capable=False,schedule_eligible=False,
            account_write=False,time=None,effects=[])
    except Exception:
        failed=True
    if failed:raise RuntimeFault('canvas-instructor-sources-unavailable')
    return result

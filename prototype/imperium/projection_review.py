"""Occurrence-specific planning evidence, separate from seven-key raw citations.

Only a host-produced preview may enter this path. Validation binds source bytes
and selected instance; it does not independently prove recurrence expansion.
No account, inference, worker, filesystem scan or external action occurs here.
"""
import hashlib
import json
from .broker import Rejected
from .projection_candidates import projection_candidates,ProjectionCandidateError

ENGINE_PROFILE='calendar-projection-v1/icalendar-7.3.0/recurring-3.8.2/tzdata-2026.5'
CAP=262144


def initialize(db):
    db.execute('''CREATE TABLE IF NOT EXISTS reviewed_projection_context(
        review_id TEXT PRIMARY KEY, instance_key TEXT NOT NULL UNIQUE,
        context TEXT NOT NULL)''')


def _encode(value):
    try:
        raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
        if len(raw.encode('utf-8'))>CAP:raise ValueError()
        return raw
    except (ValueError,TypeError,UnicodeError,RecursionError):
        raise Rejected('projection review context format') from None


def validate(snapshot,context,citation,quote):
    if (type(context) is not dict or set(context)!={'kind','instance_id','engine_profile','preview'}
            or context['kind']!='calendar-instance-v1' or context['engine_profile']!=ENGINE_PROFILE
            or type(context['instance_id']) is not str or len(context['instance_id'])>300):
        raise Rejected('projection review context format')
    encoded=_encode(context)
    try:
        checked=json.loads(encoded)
        batch=projection_candidates(checked['preview'],snapshot.content,snapshot)
    except (ValueError,TypeError,KeyError):
        raise Rejected('projection review source mismatch') from None
    matches=[row for row in batch['candidates'] if row['instance_id']==checked['instance_id']]
    if (len(matches)!=1 or matches[0]['citation']!=citation or matches[0]['quote']!=quote
            or matches[0]['confirmable'] is not True):
        raise Rejected('projection review instance mismatch')
    key_fields=[snapshot.source_id,snapshot.grant_id,snapshot.generation,snapshot.revision,
                snapshot.sha256,snapshot.store_epoch,ENGINE_PROFILE,checked['instance_id'],citation]
    key=hashlib.sha256(_encode(key_fields).encode('utf-8')).hexdigest()
    # A projection id/window is deliberately absent from the identity key. The
    # same source instance in a later window must not create a duplicate row.
    return key,encoded,matches[0]


def current(db,snapshot,row):
    stored=db.execute('SELECT * FROM reviewed_projection_context WHERE review_id=?',(row['id'],)).fetchone()
    if stored is None:
        if row['projection_key'] is not None:raise Rejected('projection review evidence missing')
        return None
    if row['projection_key']!=stored['instance_key']:
        raise Rejected('projection review identity stale')
    try:context=json.loads(stored['context'])
    except (ValueError,TypeError):raise Rejected('projection review context corrupt') from None
    key,_,candidate=validate(snapshot,context,json.loads(row['citation']),row['quote'])
    if key!=stored['instance_key']:raise Rejected('projection review identity stale')
    return {'kind':context['kind'],'instance_id':context['instance_id'],
            'engine_profile':context['engine_profile'],
            'window_start':context['preview']['window_start'],'window_end':context['preview']['window_end'],
            'derived':candidate['derived'],'evidence':candidate['evidence'],
            'authority':'human-reviewed planning; derived dates are not literal source quotes'}

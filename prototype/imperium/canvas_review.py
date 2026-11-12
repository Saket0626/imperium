"""Stored Canvas evidence context; human planning labels are not source truth."""
import hashlib
import json

from .broker import Rejected
from .canvas_review_evidence import validate_canvas_review_evidence


def initialize(db):
    db.execute('''CREATE TABLE IF NOT EXISTS reviewed_canvas_context(
        review_id TEXT PRIMARY KEY, assignment_key TEXT NOT NULL UNIQUE,
        context TEXT NOT NULL)''')


def validate(snapshot, evidence):
    result = validate_canvas_review_evidence(snapshot, evidence)
    if result['status'] != 'canvas-review-evidence':
        raise Rejected('Canvas review evidence invalid')
    checked = result['evidence']
    encoded = json.dumps(checked, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    key = hashlib.sha256(encoded.encode('utf-8')).hexdigest()
    return key, encoded, checked['fields']['/name']['value'], checked['citations']['/name']


def current(db, snapshot, row):
    stored = db.execute('SELECT * FROM reviewed_canvas_context WHERE review_id=?', (row['id'],)).fetchone()
    if stored is None or row['canvas_key'] is None:
        raise Rejected('Canvas review evidence missing')
    if row['projection_key'] is not None or db.execute(
            'SELECT 1 FROM reviewed_projection_context WHERE review_id=?', (row['id'],)).fetchone():
        raise Rejected('Canvas review context conflict')
    try:
        evidence = json.loads(stored['context'])
    except (ValueError, TypeError, RecursionError):
        raise Rejected('Canvas review context corrupt') from None
    key, _, quote, name_citation = validate(snapshot, evidence)
    # Type-sensitive citation validation is done via the entire bundle. Match
    # its exact canonical string here so bool/int equivalence cannot replay it.
    canonical = json.dumps(name_citation, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    if (key != stored['assignment_key'] or key != row['canvas_key']
            or row['quote'] != quote or row['citation'] != canonical):
        raise Rejected('Canvas review identity stale')
    return {'kind': 'canvas-human-planning-v1', 'evidence': evidence,
            'authority': 'human-supplied applicability and timing; supplied snapshot claims only',
            'student_identity': 'unverified', 'freshness': 'unverified',
            'submission': 'unverified', 'signup': 'unverified'}

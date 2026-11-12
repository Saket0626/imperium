"""Closed multi-field evidence for future human Canvas planning review.

Pure and deliberately non-admitting: a current broker grant and explicit human
applicability/timing review remain required. No title-only deadline evidence,
raw JSON quote, automatic date normalization, or authenticated student claim.
"""
from .canvas_citation import POINTERS, canvas_field_evidence


KIND = 'canvas-assignment-review-evidence-v1'
AUTHORITY = 'supplied-snapshot-only; human applicability and timing review required'
_KEYS = frozenset({'kind', 'fields', 'citations', 'authority', 'schedule_eligible'})


def _refused(reason):
    return {'status': 'refused', 'reason': reason}


def build_canvas_review_evidence(snapshot):
    """Bind every supported field, including missing/null flags and dates.

    All fields share the same resource hash, generation and store epoch. This
    binds the supplied claims together without choosing among override dates.
    Omitted HTML, submission, overrides and unknown content never enter here.
    """
    fields, citations = {}, {}
    for pointer in sorted(POINTERS):
        evidence = canvas_field_evidence(snapshot, pointer)
        if evidence.get('status') != 'canvas-field-evidence':
            return _refused('source')
        fields[pointer] = evidence['field']
        citations[pointer] = evidence['citation']
    return {'status': 'canvas-review-evidence', 'evidence': {
        'kind': KIND, 'fields': fields, 'citations': citations,
        'authority': AUTHORITY, 'schedule_eligible': False,
    }}


def validate_canvas_review_evidence(snapshot, evidence):
    """Regenerate a closed bundle from source, refusing partial/mixed claims.

    Explicit scalar types avoid Python's True == 1 equality weakening field or
    generation checks. Compare only bounded schema-shaped values, never arbitrary
    caller objects. Accepted output is regenerated, not caller-owned data.
    """
    if (type(evidence) is not dict or set(evidence) != _KEYS
            or type(evidence['kind']) is not str or evidence['kind'] != KIND
            or type(evidence['authority']) is not str or evidence['authority'] != AUTHORITY
            or evidence['schedule_eligible'] is not False):
        return _refused('schema')
    for name in ('fields', 'citations'):
        if type(evidence[name]) is not dict or set(evidence[name]) != POINTERS:
            return _refused('coverage')
    current = build_canvas_review_evidence(snapshot)
    if current['status'] != 'canvas-review-evidence':
        return current
    expected = current['evidence']
    for name in ('fields', 'citations'):
        for pointer in POINTERS:
            actual, wanted = evidence[name][pointer], expected[name][pointer]
            if type(actual) is not dict or set(actual) != set(wanted):
                return _refused('field-schema')
            if any(type(actual[key]) is not type(value) or actual[key] != value
                   for key, value in wanted.items()):
                return _refused('source-mismatch')
    return current

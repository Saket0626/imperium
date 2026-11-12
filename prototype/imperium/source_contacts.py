"""Display-only address claims from selected plain sources or typed Canvas rosters.

No model, role assignment, recipient binding, network, store, header decoding or
send authority. This is deliberately NOT a general email address validator.
The caller must separately establish that the supplied snapshot is still current.
Future binding must rederive candidates and compare the full five-field source key,
including envelope store_epoch; a plain-text row citation alone is insufficient.
"""
import hashlib
import re
import uuid

from .broker import SourceSnapshot
from .runtime import RuntimeFault

_TOKEN = re.compile(r'\S+')
_LOCAL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9._+\-]{0,62}[A-Za-z0-9])?\Z')
_LABEL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\Z')


def _address(token):
    if not 3 <= len(token) <= 254 or not token.isascii() or token.count('@') != 1:
        return False
    local, domain = token.split('@')
    if not _LOCAL.fullmatch(local) or '..' in local or len(domain) > 253:
        return False
    labels = domain.split('.')
    return (len(labels) >= 2 and all(_LABEL.fullmatch(label) for label in labels)
            and 2 <= len(labels[-1]) <= 63 and labels[-1].isalpha())


def _metadata(snapshot):
    if type(snapshot) is not SourceSnapshot or type(snapshot.content) is not bytes:
        raise RuntimeFault('contacts-source')
    if type(snapshot.source_id) is not str or type(snapshot.revision) is not str:
        raise RuntimeFault('contacts-profile')
    message = snapshot.revision == 'selected-gmail-message-v1' and snapshot.source_id.startswith('message:')
    text = snapshot.revision == 'selected-text-v1' and snapshot.source_id.startswith('selected:')
    roster = snapshot.revision == 'selected-canvas-roster-v1' and snapshot.source_id.startswith('canvas-roster:')
    if not (message or text or roster):
        raise RuntimeFault('contacts-profile')
    if not 1 <= len(snapshot.content) <= (65536 if message else 16384):
        raise RuntimeFault('contacts-bounds')
    prefix_id = 'canvas-roster:' if roster else ('message:' if message else 'selected:')
    if len(snapshot.source_id) != len(prefix_id) + 36:
        raise RuntimeFault('contacts-profile')
    identity = snapshot.source_id[len(prefix_id):]
    valid = False
    try:
        valid = str(uuid.UUID(identity)) == identity
    except ValueError:
        pass
    prefix = 'canvas-roster-upload:' if roster else ('message-upload:' if message else 'upload:')
    if not valid or type(snapshot.grant_id) is not str or snapshot.grant_id != prefix + identity:
        raise RuntimeFault('contacts-profile')
    if type(snapshot.generation) is not int or not 1 <= snapshot.generation <= 2**63-1:
        raise RuntimeFault('contacts-generation')
    epoch = snapshot.store_epoch
    good_epoch = False
    if type(epoch) is str and 1 <= len(epoch) <= 80 and epoch.strip() and '\x00' not in epoch:
        try:
            good_epoch = len(epoch.encode('utf-8')) <= 80
        except UnicodeError:
            pass
    if not good_epoch:
        raise RuntimeFault('contacts-epoch')
    if (type(snapshot.sha256) is not str or len(snapshot.sha256) != 64
            or any(c not in '0123456789abcdef' for c in snapshot.sha256)
            or hashlib.sha256(snapshot.content).hexdigest() != snapshot.sha256):
        raise RuntimeFault('contacts-hash')
    return 'roster' if roster else message


def source_contacts(snapshot):
    message = _metadata(snapshot)
    if message == 'roster':
        return _roster_contacts(snapshot)
    if message:
        from .gmail_message import decode_gmail_message
        decoded = decode_gmail_message(snapshot.content)
        if decoded.get('status') != 'gmail-message' or decoded.get('coverage') != 'complete':
            raise RuntimeFault('contacts-message-coverage')
        units = decoded['texts']
    else:
        failed, content = False, None
        try:
            content = snapshot.content.decode('utf-8')
        except UnicodeError:
            failed = True
        if failed:
            raise RuntimeFault('contacts-encoding')
        units = [{'text': content, 'path': None}]
    plans, attempts, omitted = [], 0, 0
    for unit in units:
        content = unit['text']
        if '\x00' in content:
            raise RuntimeFault('contacts-text')
        tokens = [m for m in _TOKEN.finditer(content) if '@' in m.group()]
        attempts += len(tokens)
        if attempts > 10:
            raise RuntimeFault('contacts-count-bound')
        accepted = [m for m in tokens if _address(m.group())]
        omitted += len(tokens) - len(accepted)
        context_ok = len(content.encode('utf-8')) <= 768 and len(tokens) == len(accepted)
        plans.extend((unit, match, context_ok) for match in accepted)
    rows = []
    for unit, match, context_ok in plans:
        content, quote = unit['text'], match.group()
        start = len(content[:match.start()].encode('utf-8'))
        end = start + len(quote.encode('utf-8'))
        if message:
            from .gmail_citation import validate_gmail_citation
            citation = dict(basis='gmail-decoded-part-v1', source_id=snapshot.source_id,
                revision=snapshot.revision, grant_generation=snapshot.generation, store_epoch=snapshot.store_epoch,
                resource_sha256=snapshot.sha256, part_path=unit['path'], decoded_sha256=unit['decoded_sha256'],
                quote_start=start, quote_end=end, offset_basis='decoded-utf8-bytes')
            if validate_gmail_citation(snapshot, citation, quote)['status'] != 'gmail-citation':
                raise RuntimeFault('contacts-citation')
        else:
            from .reviewed_obligations import validate_citation
            citation = dict(source_id=snapshot.source_id, revision=snapshot.revision, sha256=snapshot.sha256,
                grant_generation=snapshot.generation, start=start, end=end, offset_basis='utf8-bytes')
            validate_citation(snapshot, citation, quote)
        rows.append(dict(candidate_index=len(rows), address_claim=quote, quote=quote, citation=citation,
            complete_plain_context=content if context_ok else None,
            context_coverage='complete supplied plain unit' if context_ok else 'not displayed; long unit or unsupported address token; inspect selected source',
            role='unclassified address text; not verified instructor or recipient',
            provenance='message-body-claimed' if message else 'selected-text-claimed', contact_verified=False))
    return dict(status='source-contact-evidence', profile='literal-ascii-contact-evidence-v1', candidates=rows,
        examined_tokens=attempts, omitted_tokens=omitted,
        coverage='whole whitespace-delimited ASCII address tokens only; no trimming, wrappers, headers, obfuscation or role inference; other addresses may exist',
        authority='read-only supplied source claims; no identity, ownership, deliverability or recipient verification',
        contact_verified=False, recipient_bound=False, send_capable=False, effects=[],
        source=dict(source_id=snapshot.source_id, revision=snapshot.revision, sha256=snapshot.sha256,
                    grant_generation=snapshot.generation, store_epoch=snapshot.store_epoch))


def _roster_contacts(snapshot):
    # Import at call time: the pure Canvas decoder uses this module's narrow
    # address grammar. Never scan JSON text for addresses or infer a recipient
    # from login_id, names, unmatched users, or unrelated JSON fields.
    from .canvas_instructors import canvas_roster_claims
    parsed = canvas_roster_claims(snapshot.content)
    if parsed.get('status') != 'canvas-roster-claims':
        raise RuntimeFault('contacts-roster')
    claims = parsed['claims']
    candidates = []
    omitted = 0
    source = dict(source_id=snapshot.source_id, revision=snapshot.revision,
                  sha256=snapshot.sha256, grant_generation=snapshot.generation,
                  store_epoch=snapshot.store_epoch)
    for enrollment in claims['teacher_enrollments']:
        person = enrollment['person']
        email = person.get('email', {})
        if person['state'] != 'supplied-user' or email.get('state') != 'value':
            omitted += 1
            continue
        if len(candidates) == 10:
            raise RuntimeFault('contacts-count-bound')
        field = person['citations']['email']
        citation = dict(source, basis='selected-canvas-roster-field-v1',
                        wrapper_sha256=parsed['wrapper_sha256'],
                        wrapper_field=parsed['resource_fields']['users'],
                        field=field)
        candidates.append(dict(candidate_index=len(candidates),
            address_claim=email['value'], quote=email['value'], citation=citation,
            complete_plain_context=None,
            context_coverage='typed supplied field; no plain-text model context',
            role='supplied TeacherEnrollment claim; not verified instructor or recipient',
            provenance='supplied-canvas-roster-claimed', contact_verified=False,
            course_id=claims['course_id'], enrollment_claim=enrollment,
            course_citations=claims['course_citations'],
            unresolved=claims['unresolved']))
    return dict(status='source-contact-evidence', profile='supplied-canvas-contact-evidence-v1',
        candidates=candidates, examined_tokens=len(claims['teacher_enrollments']),
        omitted_tokens=omitted, coverage=claims['coverage'], authority=claims['authority'],
        unresolved=claims['unresolved'], course_id=claims['course_id'],
        course_selected=False, contact_verified=False, recipient_bound=False,
        send_capable=False, schedule_eligible=False, effects=[], source=source)

"""Read-only selected-upload/history consistency; claims never become consent.

Only the four selected-upload tables and their linked raw sources/acquisitions
are checked. Other acquisitions, Canvas API permits and all other relationships
remain unchecked. No paths, accounts, model, current-page or clock are accessed.
"""
import json

from imperium.runtime import RuntimeFault
from imperium.selected_text import validate_upload
from imperium.selected_calendar import validate_calendar_upload
from imperium.selected_gmail import validate_message_upload
from imperium.selected_canvas import (validate_canvas_upload, validate_canvas_courses_upload,
                                      validate_canvas_roster_upload)
from imperium.browser_selection import validate_browser_selection, _ORIGIN, _FILENAME
from tools.state_retained_content import require_retained_content
from tools.state_provider_receipts import _uuid, _unique, _nonfinite
from tools.state_rows import _rows

_KINDS = (
    ('text','selected_uploads','selected:','upload:','selected-text',validate_upload),
    ('calendar','selected_calendar_uploads','calendar:','calendar-upload:','selected-calendar',validate_calendar_upload),
    ('message','selected_message_uploads','message:','message-upload:','selected-gmail-message',validate_message_upload),
    ('canvas','selected_canvas_uploads','canvas:','canvas-upload:','selected-canvas-assignment',validate_canvas_upload),
    ('canvas-courses','selected_canvas_course_uploads','canvas-courses:','canvas-courses-upload:','selected-canvas-courses',validate_canvas_courses_upload),
    ('canvas-roster','selected_canvas_roster_uploads','canvas-roster:','canvas-roster-upload:','selected-canvas-roster',validate_canvas_roster_upload))


def _chunks(content):
    if type(content) is not bytes or not 1 <= len(content) <= 16384:
        raise ValueError()
    chunks, current, size = [], '', 0
    for char in content.decode('utf-8'):
        width = len(char.encode('utf-8'))
        if size + width > 1024:
            chunks.append(current); current = ''; size = 0
        current += char; size += width
    if current:chunks.append(current)
    return chunks


def require_selected_history(db, expected_schema_sha256, *, canvas_retention=False):
    """Validate <=1000 selected rows per known table without renewing authority.

    Source bytes are revalidated with existing pure upload parsers; browser
    packet hashes are rebuilt from the retained text and closed claims. Flags
    are retained assertions, not proof of a human gesture or current permission.
    Missing or contradictory linked source/acquisition rows refuse unchanged.
    """
    try:
        require_retained_content(db, expected_schema_sha256, canvas_retention=canvas_retention)
        tables = {name for (name,) in _rows(db,"SELECT name FROM main.sqlite_master WHERE type='table'")}
        for table in ['source_acquisitions'] + [kind[1] for kind in _KINDS if kind[1] in tables]:
            if not 0 <= _rows(db,'SELECT count(*) FROM main.'+table)[0][0] <= 1000:
                raise ValueError()
        sources = {identifier:(content,revision,digest,grant,generation) for identifier,content,revision,digest,grant,generation in _rows(db,
            'SELECT id,content,revision,sha256,grant_id,generation FROM main.sources')}
        acquisitions = dict(_rows(db,'SELECT source_id,metadata FROM main.source_acquisitions'))
        retained = browser_count = 0
        for kind,table,prefix,grant_prefix,capability,validator in _KINDS:
            if table not in tables:continue
            for identifier,filename,digest,source_id,grant_id,origin in _rows(db,
                    'SELECT id,filename,sha256,source_id,grant_id,origin FROM main.'+table):
                _uuid(identifier)
                if source_id != prefix+identifier or grant_id != grant_prefix+identifier or source_id not in sources:
                    raise ValueError()
                content,revision,source_sha,source_grant,generation = sources[source_id]
                raw = acquisitions.get(source_id)
                if (revision != capability+'-v1' or source_sha != digest or source_grant != grant_id or generation != 1
                        or type(raw) is not str or not 1 <= len(raw.encode('utf-8')) <= 16384):
                    raise ValueError()
                metadata = json.loads(raw,object_pairs_hook=_unique,parse_constant=_nonfinite)
                if (type(metadata) is not dict or metadata.get('human_selected') is not True
                        or metadata.get('acknowledged') is not True or type(metadata.get('bytes')) is not int):
                    raise ValueError()
                if kind == 'text' and metadata.get('profile') == 'browser-selection-v1':
                    record = validate_browser_selection(dict(version=1,kind='browser-selection',text=content.decode('utf-8'),
                        source=metadata.get('browser_claims'),authority='read-only-source',page='unverified'))
                    expected = dict(origin=_ORIGIN,basename=_FILENAME,bytes=len(content),sha256=digest,
                        human_selected=True,acknowledged=True,profile='browser-selection-v1',packet_sha256=record.packet_sha256,
                        browser_claims=record.claims()['source'],page='unverified',
                        scope='this confirmed supplied text only; no browser/account access or contact verification')
                    if filename != _FILENAME or origin != _ORIGIN:
                        raise ValueError()
                    browser_count += 1
                else:
                    record = validator(filename,_chunks(content),True)
                    expected = dict(origin=record.origin,basename=record.filename,bytes=len(content),sha256=digest,
                        human_selected=True,acknowledged=True,
                        scope='this supplied '+kind+' only; no path, folder watch or external destination')
                    if origin != record.origin:
                        raise ValueError()
                if record.content != content or record.sha256 != digest or metadata != expected:
                    raise ValueError()
                retained += 1
        return dict(profile='imperium-retained-selected-upload-history-v1',
                    selected_count=retained,browser_claim_count=browser_count,
                    selected_history_consistency_validated=True,semantic_rows_validated=False,
                    provenance_validated=False,consent_renewed=False,ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-selected-history-unavailable') from None

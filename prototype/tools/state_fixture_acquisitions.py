"""Closed selected-upload + synthetic selected-file acquisition prerequisite.

Historical file identity and supplied claims never prove a current file, read
grant, coherent snapshot or provenance. No file is opened or name followed.
Canvas API and unknown acquisition profiles refuse, preserving all stored rows.
"""
import json

from imperium.runtime import RuntimeFault
from imperium.selected_file import COHERENCE, _basename
from tools.state_selected_history import require_selected_history, _KINDS
from tools.state_provider_receipts import _unique, _nonfinite
from tools.state_rows import _rows


def _fixture_acquisition(identifier, raw, source):
    if source is None or type(raw) is not str or not 1 <= len(raw.encode('utf-8')) <= 8192:
        raise ValueError()
    metadata = json.loads(raw,object_pairs_hook=_unique,parse_constant=_nonfinite)
    if type(metadata) is not dict or set(metadata) != {'kind','source_id','selected_name','revision','revision_origin',
            'sha256','grant_id','generation','file_identity','coherence'}:
        raise ValueError()
    content,revision,digest,grant,generation = source
    if (metadata['kind'] != 'synthetic-selected-text' or metadata['source_id'] != identifier
            or metadata['revision'] != revision or metadata['revision_origin'] != 'caller-label'
            or metadata['sha256'] != digest or metadata['grant_id'] != grant
            or type(metadata['generation']) is not int or metadata['generation'] != generation
            or metadata['coherence'] != COHERENCE):
        raise ValueError()
    _basename(metadata['selected_name'])
    for value,bound in [(identifier,120),(revision,120),(grant,80)]:
        if not 1 <= len(value.encode('utf-8')) <= bound:
            raise ValueError()
    content.decode('utf-8')
    identity = metadata['file_identity']
    if (type(identity) is not dict or set(identity) != {'device','inode','size','mtime_ns','ctime_ns','nlink'}
            or any(type(value) is not int or value.bit_length() > 128 for value in identity.values())
            or identity['device'] < 0 or identity['inode'] < 0
            or identity['size'] != len(content) or identity['nlink'] != 1):
        raise ValueError()


def require_fixture_acquisitions(db, expected_schema_sha256):
    """Check <=1000 acquisitions after selected/base/schema/scalar gates.

    Plain registered sources may lack acquisition rows. Every acquisition not
    linked to a validated selected upload must be the exact synthetic-file
    record. Other tables and general populated-state readiness remain unchecked.
    """
    try:
        selected = require_selected_history(db, expected_schema_sha256)
        tables = {name for (name,) in _rows(db,"SELECT name FROM main.sqlite_master WHERE type='table'")}
        selected_ids = set()
        for _,table,_,_,_,_ in _KINDS:
            if table in tables:
                selected_ids.update(identifier for (identifier,) in _rows(db,'SELECT source_id FROM main.'+table))
        sources = {identifier:(content,revision,digest,grant,generation) for identifier,content,revision,digest,grant,generation in _rows(db,
            'SELECT id,content,revision,sha256,grant_id,generation FROM main.sources')}
        count = 0
        for identifier,raw in _rows(db,'SELECT source_id,metadata FROM main.source_acquisitions'):
            if identifier in selected_ids:continue
            _fixture_acquisition(identifier,raw,sources.get(identifier))
            count += 1
        return dict(profile='imperium-retained-selected-and-fixture-acquisitions-v1',
                    fixture_acquisition_count=count,selected_count=selected['selected_count'],
                    fixture_acquisition_consistency_validated=True,semantic_rows_validated=False,
                    provenance_validated=False,consent_renewed=False,ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-fixture-acquisitions-unavailable') from None

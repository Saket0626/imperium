"""Retained planning row self-consistency only; not source/context validation.

Counts only. The base gate reads raw sources for self-SHA validation; this
helper adds no citation-to-source comparison. No current grants, clocks,
eligibility, planning or writes. Historical citations may outlive overwritten
sources. Caller owns pins, snapshots, lease/flock/filesystem; context and
population gates remain separate.
"""
import json
import re
from imperium.runtime import RuntimeFault
from imperium.reviewed_inputs import validate_human
from imperium.reviewed_obligations import _CITATION_KEYS
from imperium.gmail_citation import _KEYS as MESSAGE_KEYS, _citation_reason
from imperium.canvas_citation import _KEYS as CANVAS_KEYS, BASIS as CANVAS_BASIS, REVISION as CANVAS_REVISION
from imperium.canvas_assignment import PROFILE as CANVAS_PROFILE
from imperium.broker import SourceSnapshot
from tools.state_retained_content import require_retained_content, _text, _generation
from tools.state_provider_receipts import _uuid, _unique, _nonfinite
from tools.state_rows import _rows


def _json(raw, cap):
    if type(raw) is not str or not 1 <= len(raw.encode('utf-8')) <= cap: raise ValueError()
    value = json.loads(raw,object_pairs_hook=_unique,parse_constant=_nonfinite)
    if type(value) is not dict: raise ValueError()
    return value


def _sha(value):
    if type(value) is not str or re.fullmatch('[0-9a-f]{64}',value) is None: raise ValueError()


def require_obligation_rows(db, expected_schema_sha256, *, canvas_retention=False):
    try:
        require_retained_content(db, expected_schema_sha256, canvas_retention=canvas_retention)
        tables = {r[0] for r in _rows(db,"SELECT name FROM main.sqlite_master WHERE type='table'")}
        count = _rows(db,'SELECT count(*) FROM main.reviewed_obligations')[0][0] if 'reviewed_obligations' in tables else 0
        if not 0 <= count <= 1000: raise ValueError()
        kinds = dict(raw=0,message=0,canvas=0)
        if 'reviewed_obligations' in tables:
            for identifier,source,grant,generation,revision,digest,epoch,raw,quote,human,forgotten,projection,canvas in _rows(db,
                    'SELECT id,source_id,grant_id,generation,revision,sha256,store_epoch,citation,quote,human,forgotten,projection_key,canvas_key FROM main.reviewed_obligations'):
                _uuid(identifier); _uuid(epoch); _text(source,120); _text(grant,80); _text(revision,120)
                _generation(generation); _sha(digest)
                if type(forgotten) is not int or forgotten not in (0,1): raise ValueError()
                for key in (projection,canvas):
                    if key is not None: _sha(key)
                if projection is not None and canvas is not None: raise ValueError()
                fields = _json(human,8192); validate_human(quote,fields)
                citation = _json(raw,2048)
                if (citation.get('source_id') != source or citation.get('revision') != revision
                        or type(citation.get('grant_generation')) is not int
                        or citation['grant_generation'] != generation): raise ValueError()
                if set(citation) == _CITATION_KEYS:
                    if (canvas is not None or revision in (CANVAS_REVISION,'canvas-api-response-v1','selected-gmail-message-v1')
                            or source.startswith(('canvas:','canvas-api:'))
                            or citation['sha256'] != digest or citation['offset_basis'] != 'utf8-bytes'
                            or not quote.strip()): raise ValueError()
                    start,end = citation['start'],citation['end']
                    if (type(start) is not int or type(end) is not int or not 0 <= start < end <= 65536
                            or end-start != len(quote.encode('utf-8'))): raise ValueError()
                    kinds['raw'] += 1
                elif set(citation) == MESSAGE_KEYS:
                    if canvas is not None or revision != 'selected-gmail-message-v1' or not source.startswith('message:'): raise ValueError()
                    suffix=source[len('message:'):]; _uuid(suffix)
                    if grant != 'message-upload:'+suffix: raise ValueError()
                    snapshot=SourceSnapshot(source,b'',revision,digest,grant,generation,epoch)
                    if _citation_reason(citation,snapshot) is not None: raise ValueError()
                    if not 0 <= citation['quote_start'] < citation['quote_end'] <= 65536 or citation['quote_end']-citation['quote_start'] != len(quote.encode('utf-8')): raise ValueError()
                    if not quote: raise ValueError()
                    kinds['message'] += 1
                elif set(citation) == CANVAS_KEYS:
                    if (canvas is None or projection is not None or revision != CANVAS_REVISION
                            or not source.startswith('canvas:') or fields['role'] != 'assignment-due'): raise ValueError()
                    suffix=source[len('canvas:'):]; _uuid(suffix)
                    if (grant != 'canvas-upload:'+suffix or citation['basis'] != CANVAS_BASIS
                            or citation['profile'] != CANVAS_PROFILE or citation['store_epoch'] != epoch
                            or citation['resource_sha256'] != digest or citation['pointer'] != '/name'): raise ValueError()
                    _sha(citation['field_sha256'])
                    if raw != json.dumps(citation,ensure_ascii=False,sort_keys=True,separators=(',',':')): raise ValueError()
                    kinds['canvas'] += 1
                else: raise ValueError()
        return dict(profile='imperium-retained-obligation-row-consistency-v1',retained_count=count,
                    citation_counts=kinds,obligation_rows_consistent=True,semantic_rows_validated=False,
                    source_quotes_validated=False,contexts_validated=False,provenance_validated=False,
                    consent_renewed=False,ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-obligation-rows-unavailable') from None

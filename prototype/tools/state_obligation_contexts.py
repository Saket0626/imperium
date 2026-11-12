"""Retained context links and matching-version evidence; no current authority.

Unavailable source versions leave context semantics unconfirmed. Matching source
bytes and self-key agreement are not provenance. No engine, current grant/epoch,
clock, model or writes. Caller owns schema/parser pins, snapshots and locks.
"""
import hashlib
import re
from imperium.broker import SourceSnapshot
from imperium.canvas_review import validate as canvas_validate
from imperium.canvas_review_evidence import KIND, AUTHORITY
from imperium.canvas_citation import POINTERS
from imperium.projection_review import validate as projection_validate, ENGINE_PROFILE, _encode
from imperium.runtime import RuntimeFault
from tools.state_obligation_sources import require_obligation_sources
from tools.state_obligation_rows import _json, _sha
from tools.state_provider_receipts import _uuid
from tools.state_rows import _rows


def require_obligation_contexts(db, expected_schema_sha256, *, canvas_retention=False):
    try:
        require_obligation_sources(db, expected_schema_sha256, canvas_retention=canvas_retention)
        tables={r[0] for r in _rows(db,"SELECT name FROM main.sqlite_master WHERE type='table'")}
        contexts={}
        for table,column in (('reviewed_projection_context','instance_key'),('reviewed_canvas_context','assignment_key')):
            count=_rows(db,'SELECT count(*) FROM main.'+table)[0][0] if table in tables else 0
            if not 0 <= count <= 1000: raise ValueError()
        for table,column in (('reviewed_projection_context','instance_key'),('reviewed_canvas_context','assignment_key')):
            records={}
            if table in tables:
                for identifier,key,raw in _rows(db,'SELECT review_id,'+column+',context FROM main.'+table):
                    _uuid(identifier); _sha(key)
                    records[identifier]=(key,_json(raw,65536))
            contexts[table]=records
        sources={r[0]:r[1:] for r in _rows(db,'SELECT id,content,revision,sha256,grant_id,generation FROM main.sources')}
        rows=_rows(db,'SELECT id,source_id,grant_id,generation,revision,sha256,store_epoch,citation,quote,projection_key,canvas_key FROM main.reviewed_obligations') if 'reviewed_obligations' in tables else []
        required={table:set() for table in contexts}; matched=unconfirmed=0
        for identifier,source,grant,generation,revision,digest,epoch,raw,quote,projection,canvas in rows:
            if projection is None and canvas is None: continue
            table='reviewed_canvas_context' if canvas is not None else 'reviewed_projection_context'
            key=canvas if canvas is not None else projection; required[table].add(identifier)
            stored=contexts[table].get(identifier)
            if stored is None or stored[0] != key: raise ValueError()
            context=stored[1]; citation=_json(raw,2048)
            if canvas is not None:
                if (set(context) != {'kind','fields','citations','authority','schedule_eligible'}
                        or context['kind'] != KIND or context['authority'] != AUTHORITY
                        or context['schedule_eligible'] is not False
                        or type(context['fields']) is not dict or set(context['fields']) != POINTERS
                        or type(context['citations']) is not dict or set(context['citations']) != POINTERS
                        or _encode(context['citations']['/name']) != _encode(citation)
                        or type(context['fields']['/name']) is not dict
                        or context['fields']['/name'].get('value') != quote
                        or hashlib.sha256(_encode(context).encode('utf-8')).hexdigest() != key): raise ValueError()
            else:
                if (revision != 'selected-calendar-v1'
                        or re.fullmatch(r'calendar:[A-Za-z0-9-]{1,64}',source) is None
                        or grant != 'calendar-upload:'+source.split(':',1)[1]): raise ValueError()
                if (set(context) != {'kind','instance_id','engine_profile','preview'}
                        or context['kind'] != 'calendar-instance-v1' or context['engine_profile'] != ENGINE_PROFILE
                        or type(context['instance_id']) is not str or not 1 <= len(context['instance_id']) <= 300
                        or type(context['preview']) is not dict): raise ValueError()
                fields=[source,grant,generation,revision,digest,epoch,ENGINE_PROFILE,context['instance_id'],citation]
                if hashlib.sha256(_encode(fields).encode('utf-8')).hexdigest() != key: raise ValueError()
            available=sources.get(source)
            if available is None or available[1:] != (revision,digest,grant,generation):
                unconfirmed+=1; continue
            snapshot=SourceSnapshot(source,available[0],revision,digest,grant,generation,epoch)
            if canvas is not None:
                actual,_,actual_quote,actual_citation=canvas_validate(snapshot,context)
                if actual_quote != quote or actual_citation != citation: raise ValueError()
            else: actual,_,_=projection_validate(snapshot,context,citation,quote)
            if actual != key: raise ValueError()
            matched+=1
        if any(set(contexts[table]) != required[table] for table in contexts): raise ValueError()
        return dict(profile='imperium-retained-obligation-context-links-v1',matched_context_count=matched,
                    unconfirmed_context_count=unconfirmed,context_links_consistent=True,
                    semantic_rows_validated=False,all_historical_contexts_validated=False,
                    provenance_validated=False,consent_renewed=False,ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-obligation-contexts-unavailable') from None

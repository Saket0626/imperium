"""Retained obligations compared only with matching available source versions.

Missing or overwritten source versions remain unconfirmed historical counts.
Matching bytes are not provenance, current eligibility or consent. No context
bundle checks, current grant/epoch joins, clock, model or writes. Caller owns
trusted pins, fresh snapshots, lease/flock and filesystem duties.
"""
from imperium.broker import SourceSnapshot
from imperium.reviewed_obligations import validate_citation
from imperium.canvas_citation import validate_canvas_citation, canvas_field_evidence
from imperium.runtime import RuntimeFault
from tools.state_obligation_rows import require_obligation_rows, _json
from tools.state_rows import _rows


def require_obligation_sources(db, expected_schema_sha256, *, canvas_retention=False):
    try:
        base = require_obligation_rows(db, expected_schema_sha256, canvas_retention=canvas_retention)
        sources = {identifier:(content,revision,digest,grant,generation) for identifier,content,revision,digest,grant,generation in _rows(db,
            'SELECT id,content,revision,sha256,grant_id,generation FROM main.sources')}
        matched = missing = overwritten = 0
        if base['retained_count']:
            for source,grant,generation,revision,digest,epoch,raw,quote,canvas in _rows(db,
                    'SELECT source_id,grant_id,generation,revision,sha256,store_epoch,citation,quote,canvas_key FROM main.reviewed_obligations'):
                stored = sources.get(source)
                if stored is None:
                    missing += 1; continue
                content,actual_revision,actual_digest,actual_grant,actual_generation = stored
                if (actual_revision,actual_digest,actual_grant,actual_generation) != (revision,digest,grant,generation):
                    overwritten += 1; continue
                snapshot=SourceSnapshot(source,content,revision,digest,grant,generation,epoch)
                citation=_json(raw,2048)
                if canvas is None:
                    validate_citation(snapshot,citation,quote)
                else:
                    if validate_canvas_citation(snapshot,citation).get('status') != 'canvas-field-evidence':
                        raise ValueError()
                    field=canvas_field_evidence(snapshot,'/name')
                    if field.get('status') != 'canvas-field-evidence' or field['field'].get('value') != quote:
                        raise ValueError()
                matched += 1
        return dict(profile='imperium-retained-obligation-source-links-v1',matched_count=matched,
                    missing_source_count=missing,overwritten_source_count=overwritten,
                    present_matching_source_quotes_consistent=True,semantic_rows_validated=False,
                    all_historical_source_quotes_validated=False,contexts_validated=False,
                    provenance_validated=False,consent_renewed=False,ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-obligation-sources-unavailable') from None

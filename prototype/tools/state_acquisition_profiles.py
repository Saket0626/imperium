"""Closed read-only dispatcher for selected, fixture and Canvas acquisitions.

Stored profiles choose consistency rules, never permissions or provenance.
No migration, path opening, account access, grant renewal or startup is exposed.
Other tables still need their own closed population and semantic policy.
"""
from imperium.runtime import RuntimeFault
from imperium.canvas_account_sources import PROFILE
from tools.state_selected_history import require_selected_history, _KINDS
from tools.state_fixture_acquisitions import _fixture_acquisition
from tools.state_canvas_history import _permit_history, _canvas_source, _json
from tools.state_rows import _rows


def require_acquisition_profiles(db, expected_schema_sha256, *, canvas_retention=False):
    """Apply every known acquisition rule after exact/base/selected gates.

    A bare canvas-api: label is allowed on a plain fixture source. API metadata,
    API revision, or the writer's generation-1 child-grant tuple still demands
    the full Canvas rule. Removing only the API metadata cannot downgrade it.
    Consistently rewritten records remain forgeable; nothing proves origin.
    """
    try:
        selected = require_selected_history(db, expected_schema_sha256, canvas_retention=canvas_retention)
        permits = _permit_history(db)
        tables = {name for (name,) in _rows(db,"SELECT name FROM main.sqlite_master WHERE type='table'")}
        selected_ids = set()
        for _,table,_,_,_,_ in _KINDS:
            if table in tables:
                selected_ids.update(identifier for (identifier,) in _rows(db,'SELECT source_id FROM main.'+table))
        sources = dict((identifier,(content,revision,digest,grant,generation)) for identifier,content,revision,digest,grant,generation in _rows(db,
            'SELECT id,content,revision,sha256,grant_id,generation FROM main.sources'))
        acquisitions = dict(_rows(db,'SELECT source_id,metadata FROM main.source_acquisitions'))
        if not set(acquisitions).issubset(sources):
            raise ValueError()
        fixtures = canvas = plain = 0
        for identifier,source in sources.items():
            if identifier in selected_ids:continue
            content,revision,digest,grant,generation = source
            raw = acquisitions.get(identifier)
            metadata = _json(raw) if raw is not None else None
            api = (revision == PROFILE or (type(metadata) is dict and metadata.get('profile') == PROFILE)
                or (generation == 1 and identifier.startswith('canvas-api:')
                    and grant == 'canvas-api-source:'+identifier[len('canvas-api:'):]))
            if api:
                _canvas_source(identifier,source,raw); canvas += 1
            elif raw is not None:
                _fixture_acquisition(identifier,raw,source); fixtures += 1
            else:
                plain += 1
        return dict(profile='imperium-retained-acquisition-profiles-v1',
                    selected_count=selected['selected_count'],fixture_acquisition_count=fixtures,
                    api_source_count=canvas,plain_source_count=plain,permit_count=permits,
                    acquisition_profiles_validated=True,semantic_rows_validated=False,
                    provenance_validated=False,consent_renewed=False,ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-acquisition-profiles-unavailable') from None

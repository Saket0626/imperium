"""Closed populated-table policy plus reviewed consistency prerequisites.

Counts only, never authenticated history or current consent/readiness. Missing
counterparts/versions remain unconfirmed. Unknown populated tables and conflicting
present histories refuse without writes. Not wired into adoption or recovery.
"""
from imperium.runtime import RuntimeFault
from tools.state_compatibility import require_store_pair
from tools.state_history_pair import require_history_pair
from tools.state_acquisition_profiles import require_acquisition_profiles
from tools.state_profile_history import require_profile_history
from tools.state_obligation_sources import require_obligation_sources
from tools.state_obligation_contexts import require_obligation_contexts
from tools.state_preferences import require_preferences
from tools.state_rows import _rows

_TASKS = frozenset(('meta','grants','tasks','memory','sources','source_acquisitions','canvas_api_permits',
    'selected_uploads','selected_calendar_uploads','selected_message_uploads','selected_canvas_uploads','selected_canvas_course_uploads','selected_canvas_roster_uploads',
    'profile_grant_accounts','confirmed_profile','reviewed_obligations','reviewed_projection_context',
    'reviewed_canvas_context','local_user_statements','local_user_supersessions','local_planning_preferences'))
_PROVIDER = frozenset(('meta','effects'))


def require_population_pair(tasks,provider,catalog_bytes,catalog_sha256,inputs_sha256):
    """Caller-trusted schema/scalar pair FIRST, then closed population and rules.

    Empty unknown tables are permitted ONLY within the independently trusted
    schema catalog. This does not authenticate all joins, old versions, claims,
    clocks or grants. Caller holds fresh snapshots, lease/flock and filesystem
    identities through any separately reviewed action; no paths opened here.
    """
    try:
        pair=require_store_pair(tasks,provider,catalog_bytes,catalog_sha256,inputs_sha256)
        for kind,allowed in (('tasks',_TASKS),('provider',_PROVIDER)):
            if any(count for table,count in pair[kind]['shape']['counts'].items() if table not in allowed):
                raise ValueError()
        pin=pair['tasks']['schema_sha256']
        history=require_history_pair(tasks,provider,catalog_bytes,catalog_sha256,inputs_sha256)
        acquisitions=require_acquisition_profiles(tasks,pin)
        profile=require_profile_history(tasks,pin)
        preferences=require_preferences(tasks,pin)
        sources=require_obligation_sources(tasks,pin)
        contexts=require_obligation_contexts(tasks,pin)
        recovery=_rows(tasks,"SELECT value FROM main.meta WHERE key='recovery_required'")[0][0]=='1'
        return dict(profile='imperium-closed-retained-population-prerequisite-v1',
                    task_count=history['task_count'],effect_count=history['effect_count'],
                    pending_task_witness_count=history['pending_task_witness_count'],
                    orphan_effect_count=history['orphan_effect_count'],
                    missing_effect_receipt_count=history['missing_effect_receipt_count'],
                    selected_source_count=acquisitions['selected_count'],
                    fixture_source_count=acquisitions['fixture_acquisition_count'],
                    api_source_count=acquisitions['api_source_count'],plain_source_count=acquisitions['plain_source_count'],
                    profile_statement_count=profile['statement_count'],preference_count=preferences['retained_count'],
                    matched_quote_count=sources['matched_count'],missing_quote_source_count=sources['missing_source_count'],
                    overwritten_quote_source_count=sources['overwritten_source_count'],
                    matched_context_count=contexts['matched_context_count'],
                    unconfirmed_context_count=contexts['unconfirmed_context_count'],recovery_required=recovery,
                    closed_populated_table_policy_validated=True,scoped_prerequisites_passed=True,
                    semantic_rows_validated=False,history_authenticated=False,current_confirmation=False,
                    consent_renewed=False,ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-population-unavailable') from None

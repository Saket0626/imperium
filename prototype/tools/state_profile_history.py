"""Read-only synthetic profile history; labels are not provenance or consent.

No current eligibility, IO, initialization, writes or text output. Caller owns
trusted schema, fresh snapshots, lease/flock and filesystem duties.
"""
from imperium.personal_context import _account, _text, _window
from imperium.local_user_memory import _id
from imperium.runtime import RuntimeFault
from tools.state_retained_content import require_retained_content, _generation
from tools.state_rows import _rows


def require_profile_history(db, expected_schema_sha256):
    try:
        require_retained_content(db, expected_schema_sha256)
        tables = {r[0] for r in _rows(db,"SELECT name FROM main.sqlite_master WHERE type='table'")}
        sizes = {}
        for table in ('profile_grant_accounts','confirmed_profile'):
            sizes[table] = _rows(db,'SELECT count(*) FROM main.'+table)[0][0] if table in tables else 0
            if not 0 <= sizes[table] <= 1000: raise ValueError()
        bindings = {}
        if 'profile_grant_accounts' in tables:
            for grant,host,account in _rows(db,'SELECT grant_id,host,account_id FROM main.profile_grant_accounts'):
                _text(grant,80); _account(host,account)
                if grant in bindings: raise ValueError()
                bindings[grant] = (host,account)
        rows = {}
        if 'confirmed_profile' in tables:
            for row in _rows(db,'SELECT id,host,account_id,grant_id,generation,kind,subject,text,valid_from,valid_until,supersedes,superseded,forgotten FROM main.confirmed_profile'):
                identifier,host,account,grant,generation,kind,subject,text,start,end,parent,old,forgotten = row
                _id(identifier); _account(host,account); _text(grant,80); _generation(generation)
                _text(subject,80); _text(text,4096)
                if (_window(start,end) != (start,end) or kind not in ('preference','goal')
                        or type(old) is not int or old not in (0,1)
                        or type(forgotten) is not int or forgotten not in (0,1)
                        or bindings.get(grant) != (host,account) or identifier in rows): raise ValueError()
                if parent is not None: _id(parent)
                rows[identifier] = (host,account,grant,generation,parent,old)
        targets = set()
        for identifier,row in rows.items():
            parent = row[4]
            if parent is not None:
                if parent not in rows or parent in targets or rows[parent][:4] != row[:4] or rows[parent][5] != 1: raise ValueError()
                targets.add(parent)
            seen = {identifier}
            while parent is not None:
                if parent in seen: raise ValueError()
                seen.add(parent); parent = rows[parent][4]
        if {identifier for identifier,row in rows.items() if row[5]} != targets: raise ValueError()
        return dict(profile='imperium-retained-synthetic-profile-history-v1',
                    binding_count=sizes['profile_grant_accounts'],statement_count=sizes['confirmed_profile'],
                    profile_history_consistency_validated=True,semantic_rows_validated=False,
                    provenance_validated=False,consent_renewed=False,ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-profile-history-unavailable') from None

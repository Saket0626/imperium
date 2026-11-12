"""Read-only retained absolute-window preference consistency prerequisite.

No startup integration, historical-origin authentication, time freshness, current
selection or scheduling authority follows. Caller retains all schema/transaction,
lease/lock, fresh-connection and filesystem duties of require_local_notes.
"""
import hashlib
from imperium.day_plan import parse_work_exclusion
from imperium.local_user_memory import _id
from imperium.runtime import RuntimeFault
from tools.state_local_notes import require_local_notes, _rows


def require_preferences(db, expected_schema_sha256):
    """Check <=64 retained preferences, including revoked and old-epoch rows.

    Referenced forgotten/superseded notes remain legitimate retained history.
    Windows may be expired; reuse still needs the current host clock and explicit
    selection. Returns counts only; never initializes, changes or uses a row.
    """
    try:
        require_local_notes(db, expected_schema_sha256)
        present = _rows(db, "SELECT count(*) FROM main.sqlite_master WHERE type='table' AND name='local_planning_preferences'")[0][0]
        retained = unrevoked = 0
        if present:
            retained = _rows(db, 'SELECT count(*) FROM main.local_planning_preferences')[0][0]
            if not 0 <= retained <= 64:
                raise ValueError()
            notes = {identifier:(epoch,kind,text) for identifier,epoch,kind,text in _rows(db,
                'SELECT id,store_epoch,kind,text FROM main.local_user_statements')}
            seen, active = set(), set()
            for identifier,note_id,epoch,kind,digest,start,end,revoked in _rows(db,
                    'SELECT id,note_id,store_epoch,kind,note_sha256,start,end,revoked FROM main.local_planning_preferences'):
                _id(identifier); _id(note_id); _id(epoch)
                if (identifier in seen or note_id not in notes or type(revoked) is not int
                        or revoked not in (0,1)):
                    raise ValueError()
                stored_epoch,stored_kind,text = notes[note_id]
                if (epoch != stored_epoch or kind != stored_kind
                        or digest != hashlib.sha256(text.encode('utf-8')).hexdigest()):
                    raise ValueError()
                parse_work_exclusion(dict(start=start,end=end))
                key = (note_id,epoch,start,end)
                if revoked == 0:
                    if key in active:
                        raise ValueError()
                    active.add(key); unrevoked += 1
                seen.add(identifier)
        return dict(profile='imperium-retained-window-preference-semantics-v1',
                    retained_count=retained, unrevoked_count=unrevoked,
                    preference_semantics_validated=True, semantic_rows_validated=False,
                    consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-preferences-unavailable') from None

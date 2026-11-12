"""Read-only retained local-statement semantics; no adoption or context ingestion.

Caller owns a query-only transaction, independently trusted exact schema pin,
lease, fresh connections and filesystem checks. This checks only local note rows
and their replacement graph; all other application semantics remain unchecked.
Text never leaves this helper. Valid stored statements never confer authority.
"""
from imperium.local_user_memory import _id, _text
from imperium.runtime import RuntimeFault
from tools.state_rows import require_row_shape


def _rows(db, sql):
    cursor = db.execute(sql)
    try:
        return cursor.fetchall()
    finally:
        cursor.close()


def require_local_notes(db, expected_schema_sha256):
    """Validate at most100 retained rows and99 acyclic replacement links.

    No writes, schema initialization, source selection, epoch rotation, recovery
    clearing, grants, AI calls or receipt renewal. Old epochs remain excluded.
    This result is not full-store semantic validation or readiness to start.
    """
    try:
        shape = require_row_shape(db, expected_schema_sha256, 'tasks')
        counts = shape['counts']
        names = {'local_user_statements', 'local_user_supersessions'}
        present = names.intersection(counts)
        if present and present != names:
            raise ValueError()
        epoch = _id(_rows(db, "SELECT value FROM main.meta WHERE key='epoch'")[0][0])
        notes, links = {}, {}
        if present:
            if counts['local_user_statements'] > 100 or counts['local_user_supersessions'] > 99:
                raise ValueError()
            for identifier, stored_epoch, kind, text, forgotten in _rows(db,
                    'SELECT id,store_epoch,kind,text,forgotten FROM main.local_user_statements'):
                _id(identifier); _id(stored_epoch); _text(text)
                if (identifier in notes or kind not in ('preference', 'goal')
                        or type(forgotten) is not int or forgotten not in (0, 1)):
                    raise ValueError()
                notes[identifier] = (stored_epoch, kind, text, forgotten)
            targets = set()
            for old, new, stored_epoch in _rows(db,
                    'SELECT old_id,new_id,store_epoch FROM main.local_user_supersessions'):
                _id(old); _id(new); _id(stored_epoch)
                if old == new or old in links or new in targets or old not in notes or new not in notes:
                    raise ValueError()
                before, after = notes[old], notes[new]
                if (before[0] != stored_epoch or after[0] != stored_epoch
                        or before[1] != after[1] or before[2] == after[2] or before[3] != 1):
                    raise ValueError()
                links[old] = new; targets.add(new)
            for start in links:
                seen = set(); node = start
                while node in links:
                    if node in seen:
                        raise ValueError()
                    seen.add(node); node = links[node]
        return dict(profile='imperium-retained-local-note-semantics-v1',
                    retained_count=len(notes), replacement_count=len(links),
                    current_unforgotten_count=sum(v[0] == epoch and v[3] == 0 for v in notes.values()),
                    local_note_semantics_validated=True, semantic_rows_validated=False,
                    consent_renewed=False, ready_to_start=False)
    except Exception:
        pass
    raise RuntimeFault('state-local-notes-unavailable') from None

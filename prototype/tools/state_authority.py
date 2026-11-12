"""Explicit retained-authority quarantine candidate; NOT a startup/adoption path.

Caller owns the connection, transaction, trusted schema pin and exclusive state
lease. This is a narrow write policy, not validation of retained application
rows, filesystem provenance, SQLite containment or permission to use old data.
No commit occurs. Recovery remains required; text, receipts and permit rows are
preserved. Permit rows are history, not authority: parent grants are inactive
and their generations advance; current Canvas access also checks recovery.
"""
import sqlite3
import uuid

from imperium.runtime import RuntimeFault
from tools.state_schema import require_schema

MAX_ROWS = 10000


def _rows(db, sql):
    cursor = db.execute(sql)
    try:
        return cursor.fetchall()
    finally:
        cursor.close()


def quarantine_authority(db, expected_schema_sha256):
    """Revoke retained grants/tasks in the caller's transaction, without renewal.

    Requires default factories and query_only OFF; briefly enables query_only
    for the exact schema check, then restores OFF before bounded writes. Caller
    must exclude custom functions/collations/extensions and serialize access.
    Statement-level failures roll back this savepoint. SQLite may instead abort
    the whole transaction (for example, an interrupted write), losing earlier
    uncommitted caller work. On ANY fault abandon/close the transaction, even if
    in_transaction remains True; commit explicitly only on success. Counts are not
    readiness, row-integrity, current-source or account evidence.
    """
    saved = False
    try:
        if (type(db) is not sqlite3.Connection or db.row_factory is not None
                or db.text_factory is not str or not db.in_transaction
                or _rows(db, 'PRAGMA query_only') != [(0,)]):
            raise ValueError()
        db.execute('SAVEPOINT imperium_authority_quarantine').close()
        saved = True
        try:
            db.execute('PRAGMA query_only=ON').close()
            require_schema(db, expected_schema_sha256)
        finally:
            db.execute('PRAGMA query_only=OFF').close()
        counts = {}
        for table in ('grants', 'tasks', 'canvas_api_permits'):
            count = _rows(db, 'SELECT count(*) FROM main.' + table)[0][0]
            if type(count) is not int or not 0 <= count <= MAX_ROWS:
                raise ValueError()
            counts[table] = count
        size = _rows(db, "SELECT count(*),coalesce(sum(length(CAST(value AS BLOB))),0) FROM main.meta WHERE key IN ('epoch','recovery_required')")
        if len(size) != 1 or size[0][0] != 2 or not 1 <= size[0][1] <= 80:
            raise ValueError()
        metadata = _rows(db, "SELECT key,value FROM main.meta WHERE key IN ('epoch','recovery_required')")
        if len(metadata) != 2:
            raise ValueError()
        metadata = dict(metadata)
        epoch = metadata.get('epoch')
        if (type(epoch) is not str or str(uuid.UUID(epoch)) != epoch
                or metadata.get('recovery_required') not in ('0', '1')):
            raise ValueError()
        bad = _rows(db, '''SELECT count(*) FROM main.grants WHERE
            typeof(generation)<>'integer' OR generation<1 OR generation>9223372036854775806
            OR typeof(active)<>'integer' OR active NOT IN (0,1)''')[0][0]
        if bad:
            raise ValueError()
        db.execute("UPDATE main.meta SET value='1' WHERE key='recovery_required'").close()
        db.execute('UPDATE main.grants SET active=0,generation=generation+1').close()
        db.execute("UPDATE main.tasks SET desired='revoked'").close()
        db.execute('RELEASE imperium_authority_quarantine').close()
        saved = False
        return dict(profile='imperium-retained-authority-quarantine-v1',
                    recovery_required=True, counts=counts, consent_renewed=False)
    except BaseException as error:
        if saved:
            try:
                db.execute('ROLLBACK TO imperium_authority_quarantine').close()
                db.execute('RELEASE imperium_authority_quarantine').close()
            except BaseException:
                # The caller must abandon the transaction on any failure.
                pass
        if not isinstance(error, Exception):
            raise
        raise RuntimeFault('state-authority-unavailable') from None

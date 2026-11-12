"""Schema metadata comparison only; NOT wired into state adoption or startup.

Caller supplies an owned connection in a query-only transaction, with no extra
attachments/temp objects, and an independently trusted release schema digest.
No path is opened, application row selected, migration made, or consent renewed.
A matching schema does not establish row validity, integrity, or provenance.
Encoding is pinned because BINARY text order can differ with identical SQL.
Page size, auto-vacuum, journal mode and other storage settings are not pinned.
"""
import hashlib
import hmac
import json
import re
import sqlite3

from imperium.runtime import RuntimeFault

PROFILE = 'imperium-exact-sqlite-schema-encoding-v2'
MAX_OBJECTS = 128
MAX_METADATA_BYTES = 262144


def _rows(db, sql):
    cursor = db.execute(sql)
    try:
        return cursor.fetchall()
    finally:
        cursor.close()


def schema_digest(db, *, without_assignment_retention=False):
    """For trusted release construction; never learn an allowlist from old state.

The caller owns transaction/connection cleanup and filesystem/lease checks.
    This leaves that transaction open and does not change connection settings.
    Query-only is not proof that the connection was opened read-only. Caller
    must serialize use and exclude custom SQL functions, collations/extensions.
SQLite parsing/IO is not given a wall-clock or hostile-database containment bound.
"""
    try:
        if (type(db) is not sqlite3.Connection or db.row_factory is not None
                or db.text_factory is not str or not db.in_transaction
                or _rows(db, 'PRAGMA query_only') != [(1,)]):
            raise ValueError()
        databases = _rows(db, 'PRAGMA database_list')
        if (not databases or databases[0][1] != 'main'
                or any(row[1] not in ('main', 'temp') for row in databases)):
            raise ValueError()
        if _rows(db, 'SELECT count(*) FROM sqlite_temp_master') != [(0,)]:
            raise ValueError()
        # Check aggregate byte and object limits before materializing SQL text.
        count, size = _rows(db, '''SELECT count(*), coalesce(sum(
            length(CAST(type AS BLOB)) + length(CAST(name AS BLOB)) +
            length(CAST(tbl_name AS BLOB)) + coalesce(length(CAST(sql AS BLOB)),0)
            ),0) FROM main.sqlite_master''')[0]
        if not 1 <= count <= MAX_OBJECTS or not 1 <= size <= MAX_METADATA_BYTES:
            raise ValueError()
        objects = _rows(db, '''SELECT type,name,tbl_name,sql
            FROM main.sqlite_master ORDER BY type,name,tbl_name''')
        if len(objects) != count:
            raise ValueError()
        for kind, name, table, sql in objects:
            if (kind not in ('table', 'index') or type(name) is not str
                    or type(table) is not str or not name or not table
                    or (sql is None and not (kind == 'index' and name.startswith('sqlite_autoindex_')))
                    or (sql is not None and type(sql) is not str)):
                raise ValueError()
        if without_assignment_retention:
            from imperium.canvas_account_sources import CANVAS_RETENTION_TABLE

            table = 'canvas_assignment_retention'
            actual = [row for row in objects if row[2] == table]
            expected = [('index', 'sqlite_autoindex_canvas_assignment_retention_1', table, None),
                        ('table', table, table, CANVAS_RETENTION_TABLE)]
            if actual != expected:
                raise ValueError()
            objects = [row for row in objects if row[2] != table]
        version = _rows(db, 'PRAGMA main.user_version')[0][0]
        application = _rows(db, 'PRAGMA main.application_id')[0][0]
        encoding = _rows(db, 'PRAGMA main.encoding')
        if len(encoding)!=1 or len(encoding[0])!=1 or encoding[0][0] not in ('UTF-8','UTF-16le','UTF-16be'):
            raise ValueError()
        raw = json.dumps([PROFILE, version, application, encoding[0][0], objects], ensure_ascii=False,
                         separators=(',', ':')).encode('utf-8')
        return hashlib.sha256(raw).hexdigest()
    except Exception:
        pass
    raise RuntimeFault('state-schema-unavailable') from None


def require_schema(db, expected_sha256):
    """Exact comparison; returns no stored metadata, rows, or access authority."""
    if (type(expected_sha256) is not str
            or re.fullmatch('[0-9a-f]{64}', expected_sha256) is None):
        raise RuntimeFault('state-schema-unavailable')
    actual = schema_digest(db)
    if not hmac.compare_digest(actual, expected_sha256):
        raise RuntimeFault('state-schema-incompatible')
    return {'profile': PROFILE, 'schema_sha256': actual, 'schema_matches': True}

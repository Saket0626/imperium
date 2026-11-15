"""Bounded scalar row-shape prerequisite, not integrated into startup/adoption.

Caller supplies an owned query-only transaction and independently trusted exact
schema-v2 pin. This reads aggregates over application rows, not their content into
Python. No JSON, citations, hashes, dates, receipts or consent are validated.
SQLite parsing/IO/time containment, actual read-only opening, filesystem/lease
identity and excluding custom functions/collations/extensions remain caller jobs.
"""
import uuid

from imperium.broker import parse_retained_calendar_reviews, parse_tracked_goals
from imperium.runtime import RuntimeFault
from tools.state_schema import require_schema

MAX_ROWS = 10000
MAX_COLUMNS = 64
MAX_CELL_BYTES = 65536
MAX_TOTAL_BYTES = 8388608


def _rows(db, sql):
    cursor = db.execute(sql)
    try:
        return cursor.fetchall()
    finally:
        cursor.close()


def _identifier(value):
    return '"' + value.replace('"', '""') + '"'


def require_row_shape(db, expected_schema_sha256, kind):
    """Narrow storage shape only; never learns trusted profiles from retained data.

    kind is exactly tasks or provider. No settings/write/commit occur. The caller
    owns cleanup on every outcome. Missing/extra meta keys refuse rather than
    entering Broker's constructor or returning arbitrary retained status values.
    """
    try:
        if type(kind) is not str or kind not in ('tasks', 'provider'):
            raise ValueError()
        require_schema(db, expected_schema_sha256)
        tables = _rows(db, "SELECT name FROM main.sqlite_master WHERE type='table' ORDER BY name")
        counts, total = {}, 0
        for (table,) in tables:
            name = _identifier(table)
            count = _rows(db, 'SELECT count(*) FROM main.' + name)[0][0]
            if not 0 <= count <= MAX_ROWS:
                raise ValueError()
            columns = _rows(db, 'PRAGMA main.table_xinfo(' + name + ')')
            if not 1 <= len(columns) <= MAX_COLUMNS:
                raise ValueError()
            violations, sizes = [], []
            for cid, column, declared, required, default, primary, hidden in columns:
                if hidden != 0 or declared not in ('TEXT', 'BLOB', 'INTEGER', 'REAL'):
                    raise ValueError()
                col = _identifier(column)
                types = {'TEXT': "'text'", 'BLOB': "'blob'", 'INTEGER': "'integer'", 'REAL': "'integer','real'"}[declared]
                bad = '(typeof(' + col + ') NOT IN (' + types + '))'
                if declared == 'REAL':
                    bad += ' OR (' + col + ' > 1.7976931348623157e308 OR ' + col + ' < -1.7976931348623157e308)'
                size = 'coalesce(length(CAST(' + col + ' AS BLOB)),0)'
                bad += ' OR ' + size + '>' + str(MAX_CELL_BYTES)
                if required or primary:
                    violations.append('(' + col + ' IS NULL OR (' + bad + '))')
                else:
                    violations.append('(' + col + ' IS NOT NULL AND (' + bad + '))')
                sizes.append(size)
            bad, size = _rows(db, 'SELECT coalesce(sum(CASE WHEN ' + ' OR '.join(violations) +
                ' THEN 1 ELSE 0 END),0),coalesce(sum(' + '+'.join(sizes) + '),0) FROM main.' + name)[0]
            total += size
            if bad != 0 or total > MAX_TOTAL_BYTES:
                raise ValueError()
            counts[table] = count
        required = {'epoch', 'recovery_required'} if kind == 'tasks' else {'epoch'}
        optional = {'chat_appearance', 'tracked_goals', 'canvas_assignment_reminders', 'calendar_retained_review'} if kind == 'tasks' else set()
        # Bound the metadata read before materialization.
        if not len(required) <= counts.get('meta', 0) <= len(required | optional):
            raise ValueError()
        meta = dict(_rows(db, 'SELECT key,value FROM main.meta'))
        if not required <= meta.keys() <= required | optional:
            raise ValueError()
        if str(uuid.UUID(meta['epoch'])) != meta['epoch']:
            raise ValueError()
        if kind == 'tasks' and meta['recovery_required'] not in ('0', '1'):
            raise ValueError()
        if 'chat_appearance' in meta and meta['chat_appearance'] not in ('dark', 'light'):
            raise ValueError()
        if 'tracked_goals' in meta:
            parse_tracked_goals(meta['tracked_goals'])
        if 'canvas_assignment_reminders' in meta:
            from imperium.canvas_account_sources import parse_canvas_assignment_reminders
            parse_canvas_assignment_reminders(meta['canvas_assignment_reminders'])
        if 'calendar_retained_review' in meta:
            reviews = parse_retained_calendar_reviews(meta['calendar_retained_review'])
            if any(review['epoch'] != meta['epoch'] for review in reviews.values()):
                raise ValueError()
        return dict(profile='imperium-bounded-scalar-row-shape-v1', kind=kind,
                    counts=counts, stored_bytes=total, semantic_rows_validated=False,
                    consent_renewed=False)
    except Exception:
        pass
    raise RuntimeFault('state-row-shape-unavailable') from None

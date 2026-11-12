"""Inert caller-transaction quarantine for conflicting/incomplete retained pairs.

Caller holds lease/broker lock, verifies filesystem identities and persists an
ACTIVE lifecycle journal BEFORE writes. None is acquired or proved here. No
commit, reconciliation, replay, startup, recovery clearing or consent renewal.
"""
import sqlite3
from imperium.runtime import RuntimeFault
from tools.state_authority import quarantine_authority
from tools.state_compatibility import require_store_pair
from tools.state_population import _TASKS, _PROVIDER
from tools.state_rows import _rows


def quarantine_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256):
    """Require pinned schema/scalars and closed population, then revoke authority.

    Both caller transactions must already be open with default factories; tasks
    writable and provider query-only. Semantic history is intentionally NOT
    certified: present conflicts and absent counterparts must remain preserved.
    Caller should use BEGIN IMMEDIATE for tasks. Statement-level failure rolls
    back this savepoint, but SQLite may abort the entire caller transaction on
    an interrupted write, losing earlier uncommitted work. On ANY fault abandon
    and close the transaction; never assume savepoint preservation. Explicitly
    commit only on success. Provider is never written.
    """
    saved = False
    writable = False
    try:
        if (type(tasks) is not sqlite3.Connection or type(provider) is not sqlite3.Connection
                or tasks is provider or not tasks.in_transaction or not provider.in_transaction
                or tasks.row_factory is not None or tasks.text_factory is not str
                or provider.row_factory is not None or provider.text_factory is not str
                or _rows(tasks, 'PRAGMA query_only') != [(0,)]
                or _rows(provider, 'PRAGMA query_only') != [(1,)]):
            raise ValueError()
        writable = True
        tasks.execute('SAVEPOINT imperium_pair_quarantine').close()
        saved = True
        try:
            tasks.execute('PRAGMA query_only=ON').close()
            pair = require_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256)
            for kind, allowed in (('tasks', _TASKS), ('provider', _PROVIDER)):
                if any(count for table, count in pair[kind]['shape']['counts'].items() if table not in allowed):
                    raise ValueError()
        finally:
            tasks.execute('PRAGMA query_only=OFF').close()
        result = quarantine_authority(tasks, pair['tasks']['schema_sha256'])
        tasks.execute('RELEASE imperium_pair_quarantine').close()
        saved = False
        return dict(profile='imperium-retained-pair-quarantine-v1',
                    authority_counts=result['counts'], recovery_required=True,
                    semantic_rows_validated=False, history_authenticated=False,
                    history_reconciled=False, consent_renewed=False, ready_to_start=False)
    except BaseException as error:
        if writable:
            try:
                tasks.execute('PRAGMA query_only=OFF').close()
                if saved:
                    tasks.execute('ROLLBACK TO imperium_pair_quarantine').close()
                    tasks.execute('RELEASE imperium_pair_quarantine').close()
            except BaseException:
                pass  # Caller must abandon the transaction on any failure.
        if not isinstance(error, Exception):
            raise
        raise RuntimeFault('state-pair-quarantine-unavailable') from None

"""Operator-only closed-file quarantine under an ALREADY held state lease.

Not a UI/runtime/adoption route. Caller supplies independently reviewed catalog
and input hashes and explicit authority for this exact state/release. These are
not learned from retained files. Success deliberately leaves the journal ACTIVE
and recovery required; no child was reaped and no clean proof is manufactured.
Advisory locks/point-in-time identities do not contain a hostile same-user writer,
SQLite parsing, global auto-extensions, I/O delays or already dispatched actions.
"""
from contextlib import ExitStack
import fcntl
import os
import sqlite3
import threading

from imperium.runtime import RuntimeFault
from tools.owned_state import StateLease
from tools.state_compatibility import require_store_pair
from tools.state_population import _TASKS, _PROVIDER
from tools.state_preflight import (_owned_file, _sidecars_absent, _fresh_connection,
    _identity, _at, DB_NAMES, MAX_DB_BYTES, _inspection_packet,
    _validate_maintenance_inspection)
from tools.state_quarantine_pair import quarantine_store_pair


def _verify(lease, files, lock, lock_identity, marker, *, changed=False):
    _sidecars_absent(lease)
    lease._check_directory()
    if lease._read() != marker:
        raise ValueError()
    if (_identity(os.fstat(lock)) != lock_identity
            or _identity(_at(lease, 'broker.lock')) != lock_identity):
        raise ValueError()
    for name, (fd, before) in files.items():
        now = _identity(os.fstat(fd))
        if now != _identity(_at(lease, name)):
            raise ValueError()
        if changed and name == DB_NAMES[0]:
            # SQLite changes size/times, but must not replace or weaken the file.
            if now[:2] != before[:2] or now[5:] != before[5:] or not 100 <= now[2] <= MAX_DB_BYTES:
                raise ValueError()
        elif now != before:
            raise ValueError()


def _require_write_policy(db):
    """Assert fresh defaults/registries; never silently migrate journal policy.

    FULL or EXTRA synchronous and DELETE rollback journaling are required.
    Registry checks reject observed used-function overrides and extra collation
    names; they do not prove default-name collation identity or contain global
    extensions, SQLite parsing, hostile process code or hardware power loss.
    """
    if (type(db) is not sqlite3.Connection or db.row_factory is not None
            or db.text_factory is not str or db.in_transaction):
        raise ValueError()
    with ExitStack() as cursors:
        def rows(sql, limit):
            cursor=db.execute(sql);cursors.callback(cursor.close)
            return cursor.fetchmany(limit)
        if (rows('PRAGMA query_only',2) != [(0,)]
                or rows('PRAGMA synchronous',2) not in ([(2,)],[(3,)])
                or rows('PRAGMA journal_mode',2) != [('delete',)]):
            raise ValueError()
        functions=rows('PRAGMA function_list',513)
        used={'typeof','length','coalesce','sum','count'}
        if (len(functions)>512
                or any(row[0].lower() in used and row[1]!=1 for row in functions)
                or not used.issubset({row[0].lower() for row in functions if row[1]==1})):
            raise ValueError()
        collations=rows('PRAGMA collation_list',9)
        if len(collations)>8 or {row[1] for row in collations}!={'BINARY','NOCASE','RTRIM'}:
            raise ValueError()


def quarantine_closed_pair(lease, catalog_bytes, catalog_sha256, inputs_sha256):
    return _quarantine_closed_pair(lease, catalog_bytes, catalog_sha256, inputs_sha256)


def maintain_quarantine_pair(path, release_sha256, ticket, catalog_bytes,
                             catalog_sha256, inputs_sha256, *, human_confirmed,
                             expected_inspection=None, cancel_event=None):
    """Explicit operator maintenance, not a product reopen or recovery clear.

    Caller independently verifies release/catalog authority and confirms this
    exact ticket now. The literal flag is a caller assertion, not consent proof.
    An idle orphan may survive; quarantined never asserts child absence. No
    arbitrary callback, PID killing, replay, recovery clear or grant renewal.
    """
    if human_confirmed is not True:
        raise RuntimeFault('state-maintenance-unavailable')
    lease = None
    attempted = False
    try:
        event=threading.Event() if cancel_event is None else cancel_event
        if type(event) is not threading.Event or event.is_set():raise ValueError()
        if expected_inspection is not None:_validate_maintenance_inspection(expected_inspection)
        lease = StateLease(path, release_sha256)
        lease.adopt_for_maintenance(ticket)
        attempted = True  # Includes uncertain descriptor-close outcomes.
        return _quarantine_closed_pair(lease, catalog_bytes, catalog_sha256,
                                       inputs_sha256, maintenance=True, expected_inspection=expected_inspection, cancel_event=event)
    except BaseException as error:
        if not isinstance(error, Exception):
            raise
        if isinstance(error, RuntimeFault) and str(error).startswith('state-quarantine-'):
            raise
        raise RuntimeFault('state-maintenance-outcome-unknown' if attempted else
                           'state-maintenance-unavailable') from None
    finally:
        if lease is not None:
            lease.close()


def _quarantine_closed_pair(lease, catalog_bytes, catalog_sha256, inputs_sha256, *, maintenance=False, expected_inspection=None, cancel_event=None):
    """Commit only quarantine; keep lease/flock through all checks and writes.

    Preconditions refuse without changing the lifecycle journal. Immediately
    before opening the writable connection, persist ACTIVE. ANY later failure
    leaves ACTIVE/uncertain and poisons this lease; even SQLite rollback is not
    proof of a clean lifecycle. Caller closes the lease; no recovery clear here.
    Requires a fresh-process owner excluding custom SQLite registration/loading.
    """
    attempted = False
    try:
        if (type(lease) is not StateLease or lease._directory is None
                or lease._lock is None or lease._poisoned):
            raise ValueError()
        if maintenance and (type(cancel_event) is not threading.Event or cancel_event.is_set()):raise ValueError()
        marker = lease._read()
        if (marker != (lease._record, lease._digest)
                or marker[0]['phase'] not in (('active','quarantined') if maintenance else ('clean',))
                or maintenance and not lease._maintenance):
            raise ValueError()
        _sidecars_absent(lease)
        with ExitStack() as stack:
            lock, lock_identity = _owned_file(lease, 'broker.lock', stack, 0)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            files = {name: _owned_file(lease, name, stack, MAX_DB_BYTES) for name in DB_NAMES}
            if any(info[2] < 100 for fd, info in files.values()):
                raise ValueError()
            with ExitStack() as reads:
                tasks = _fresh_connection(lease.path / DB_NAMES[0], reads)
                provider = _fresh_connection(lease.path / DB_NAMES[1], reads)
                pair = require_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256)
                if maintenance and expected_inspection is not None:
                    cursor=tasks.execute("SELECT value FROM main.meta WHERE key='recovery_required'")
                    try:recovery=cursor.fetchone()[0]=='1'
                    finally:cursor.close()
                    current = _inspection_packet(
                        lease, marker[0], marker[1], lock_identity, files, recovery,
                        maintenance=True, catalog_sha=catalog_sha256, inputs_sha=inputs_sha256,
                    )
                    if (type(expected_inspection) is not dict or set(expected_inspection)!=set(current)
                            or any(type(expected_inspection[k]) is not type(v) or expected_inspection[k]!=v for k,v in current.items())):raise ValueError()

                for kind, allowed in (('tasks', _TASKS), ('provider', _PROVIDER)):
                    if any(count for table, count in pair[kind]['shape']['counts'].items() if table not in allowed):
                        raise ValueError()
            _verify(lease, files, lock, lock_identity, marker)
            if maintenance and cancel_event.is_set():raise ValueError()
            attempted = True  # A failed durable transition can have changed the marker.
            if maintenance:
                lease.begin_maintenance()
            else:
                lease.mark_active()
            marker = (lease._record, lease._digest)
            _verify(lease, files, lock, lock_identity, marker)
            with ExitStack() as writes:
                tasks = sqlite3.connect((lease.path / DB_NAMES[0]).as_uri() + '?mode=rw',
                                        uri=True, timeout=0, isolation_level=None)
                writes.callback(tasks.close)
                _require_write_policy(tasks)
                tasks.execute('BEGIN IMMEDIATE').close()
                provider = _fresh_connection(lease.path / DB_NAMES[1], writes)
                result = quarantine_store_pair(tasks, provider, catalog_bytes, catalog_sha256, inputs_sha256)
                tasks.commit()
            _verify(lease, files, lock, lock_identity, marker, changed=True)
            if maintenance:
                lease.finish_maintenance()
                marker = (lease._record, lease._digest)
                _verify(lease, files, lock, lock_identity, marker, changed=True)
            return dict(profile=('imperium-maintenance-quarantine-v1' if maintenance else
                                 'imperium-leased-closed-quarantine-v1'),
                        authority_counts=result['authority_counts'],
                        journal_phase='quarantined' if maintenance else 'active',
                        recovery_required=True, history_reconciled=False,
                        consent_renewed=False, ready_to_start=False)
    except BaseException as error:
        if attempted:
            lease._poisoned = True
        if not isinstance(error, Exception):
            raise
        raise RuntimeFault('state-quarantine-outcome-unknown' if attempted else
                           'state-quarantine-unavailable') from None

"""Read-only leased, closed-file inspection candidate; NOT wired into adoption.

Caller must have explicit authority to inspect this exact state. This helper does
not acquire that consent, adopt a UI ticket, clear recovery, start anything or
renew grants. Same-user hostile replacement and malicious SQLite parsing are not
contained. Closed-file policy refuses any WAL/SHM/journal; it never ignores one.
"""
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import json
import os
import sqlite3
import stat

from imperium.runtime import RuntimeFault
from tools.owned_state import StateLease
from tools.state_compatibility import MAX_CATALOG_BYTES, require_store_pair

# §90 reviewed for disposable integration only; NOT production/adoption approval.
CATALOG_SHA = 'ad9e3b6f3e2f226eaad476dce826411312697627e775d6a7160c8d4f4b04e92a'
COMPONENT_INPUTS_SHA = '314c2a84e3a698d99be430a5b3ea0814bf16a978df19863f67996dc72d3bb49d'
CATALOG_FILE = 'evidence/state-schema-catalog-canvas-auth-v639.json'
# Fixed current payload policy for future DISPOSABLE retained-launch integration.
PAYLOAD_POLICY_FILE = 'evidence/canvas-auth-v6-payload-policy.json'
PAYLOAD_POLICY_SHA = '401a41c202238c63e0952b3cae6d1cc1a178de4066e2906c809002646bd0166a'
DB_NAMES = ('tasks.sqlite3', 'simulated-provider.sqlite3')
MAX_DB_BYTES = 16777216


def _identity(info):
    return tuple(getattr(info,k) for k in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_uid','st_mode','st_nlink'))


def _at(lease, name):
    return os.stat(name,dir_fd=lease._directory,follow_symlinks=False)


def _sidecars_absent(lease):
    for name in DB_NAMES:
        for suffix in ('-wal','-shm','-journal'):
            try:_at(lease,name+suffix)
            except FileNotFoundError:continue
            raise ValueError()


def _owned_file(lease, name, stack, maximum):
    fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=lease._directory)
    stack.callback(os.close,fd)
    info=os.fstat(fd)
    # The enclosing state directory is checked0700 by StateLease. SQLite's
    # normal0644 files are allowed there; group/world WRITE is always refused.
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1
            or stat.S_IMODE(info.st_mode)&0o022 or not 0<=info.st_size<=maximum
            or _identity(info)!=_identity(_at(lease,name))):raise ValueError()
    return fd,_identity(info)


def _fresh_connection(path, stack):
    db=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True,timeout=0,isolation_level=None)
    stack.callback(db.close)
    if type(db) is not sqlite3.Connection or db.row_factory is not None or db.text_factory is not str:raise ValueError()
    with ExitStack() as cursors:
        cursor=db.execute('PRAGMA function_list');cursors.callback(cursor.close)
        functions=cursor.fetchmany(513)
        if len(functions)>512:raise ValueError()
        used={'typeof','length','coalesce','sum','count'}
        if (any(row[0].lower() in used and row[1]!=1 for row in functions)
                or not used.issubset({row[0].lower() for row in functions if row[1]==1})):raise ValueError()
        cursor=db.execute('PRAGMA collation_list');cursors.callback(cursor.close)
        collations=cursor.fetchmany(9)
        if len(collations)>8 or {row[1] for row in collations}!={'BINARY','NOCASE','RTRIM'}:raise ValueError()
    db.execute('PRAGMA query_only=ON').close()
    db.execute('BEGIN').close()
    return db


def _inspection_packet(lease, record, digest, lock_identity, identities, recovery, *, maintenance=False,
                       catalog_sha, inputs_sha, reviewed_planning=False):
    """Point-in-time metadata only; identical digest under the action's own locks."""
    binding = [record,digest,list(lock_identity),{name:list(value[1]) for name,value in identities.items()},
               recovery,catalog_sha,inputs_sha]
    if reviewed_planning:
        binding.append('reviewed-planning')
    opaque=hashlib.sha256(json.dumps(binding,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    packet=dict(profile='owned-state-maintenance-inspection-v1' if maintenance else 'imperium-closed-store-preflight-v1',
        state_path=str(lease.path),release_record_sha256=lease.release_sha,
        state_id=record['state_id'],revision_id=record['revision_id'],phase=record['phase'],
        marker_sha256=digest,inspection_sha256=opaque,recovery_required=recovery,ready_to_start=False)
    if maintenance:packet.update(semantic_rows_validated=False,consent_renewed=False)
    return packet


def _validate_maintenance_inspection(value):
    import re,uuid
    text=('profile','state_path','release_record_sha256','state_id','revision_id','phase','marker_sha256','inspection_sha256')
    flags=('recovery_required','ready_to_start','semantic_rows_validated','consent_renewed')
    if (type(value) is not dict or set(value)!=set(text+flags)
            or any(type(value[k]) is not str for k in text)
            or any(type(value[k]) is not bool for k in flags)
            or value['profile']!='owned-state-maintenance-inspection-v1'
            or value['phase'] not in ('active','quarantined')
            or any(value[k] for k in flags if k!='recovery_required')):raise ValueError()
    path=value['state_path']
    if (not path.startswith('/') or not 1<=len(path.encode('utf-8'))<=4096
            or any(ord(c)<32 or ord(c)==127 for c in path)):raise ValueError()
    for k in ('release_record_sha256','marker_sha256','inspection_sha256'):
        if re.fullmatch('[0-9a-f]{64}',value[k]) is None:raise ValueError()
    for k in ('state_id','revision_id'):
        if str(uuid.UUID(value[k]))!=value[k]:raise ValueError()


@contextmanager
def _hold_closed_pair(lease, catalog_bytes, *, memory_only, maintenance=False, canvas_retention=False,
                      reviewed_planning_pins=None):
    """Requires an already held phase-appropriate StateLease and stable broker lock.

    Uses fresh private connections, no function/collation registration or extension
    loading, and refuses overrides of functions used by the checks. Default-name
    collation replacement/global SQLite auto-extensions are not proven absent by
    registry inspection; the fresh-process owner still excludes such customization.
    Identity checks are point-in-time cooperative checks, not OS containment.
    """
    try:
        reviewed_planning = reviewed_planning_pins is not None
        catalog_sha, inputs_sha = reviewed_planning_pins if reviewed_planning else (CATALOG_SHA, COMPONENT_INPUTS_SHA)
        if reviewed_planning and (memory_only or maintenance or canvas_retention):
            raise ValueError()
        if (type(lease) is not StateLease or type(catalog_bytes) is not bytes
                or not 1<=len(catalog_bytes)<=MAX_CATALOG_BYTES
                or hashlib.sha256(catalog_bytes).hexdigest()!=catalog_sha
                or lease._directory is None or lease._lock is None or lease._poisoned):raise ValueError()
        lease._check_directory()
        record,digest=lease._read()
        if (record!=lease._record or digest!=lease._digest
                or record['phase'] not in (('active','quarantined') if maintenance else ('clean',))
                or maintenance and (not lease._maintenance or memory_only or canvas_retention)
                or memory_only and canvas_retention):raise ValueError()
        _sidecars_absent(lease)
        with ExitStack() as files:
            lock,lock_identity=_owned_file(lease,'broker.lock',files,0)
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            identities={}
            for name in DB_NAMES:
                fd,identity=_owned_file(lease,name,files,MAX_DB_BYTES)
                if identity[2]<100:raise ValueError()
                identities[name]=(fd,identity)
            with ExitStack() as connections:
                tasks=_fresh_connection(lease.path/DB_NAMES[0],connections)
                provider=_fresh_connection(lease.path/DB_NAMES[1],connections)
                memory_policy = None
                if reviewed_planning:
                    from .state_reviewed_planning import require_reviewed_planning_pair
                    result = require_reviewed_planning_pair(tasks, provider, catalog_bytes, catalog_sha, inputs_sha)
                elif canvas_retention:
                    from .state_canvas_history import require_canvas_retention_reopen_state
                    result = require_canvas_retention_reopen_state(
                        tasks, provider, catalog_bytes, CATALOG_SHA, COMPONENT_INPUTS_SHA)
                else:
                    result = require_store_pair(tasks,provider,catalog_bytes,CATALOG_SHA,COMPONENT_INPUTS_SHA)
                    if memory_only:
                        from .state_memory_only import require_memory_only_pair
                        memory_policy = require_memory_only_pair(
                            tasks, provider, catalog_bytes, CATALOG_SHA, COMPONENT_INPUTS_SHA)
                cursor=tasks.execute("SELECT value FROM main.meta WHERE key='recovery_required'")
                try:recovery=cursor.fetchone()[0]=='1'
                finally:cursor.close()
            # Connections are closed BEFORE checking that held files/paths stayed.
            _sidecars_absent(lease)
            if _identity(os.fstat(lock))!=lock_identity or _identity(_at(lease,'broker.lock'))!=lock_identity:raise ValueError()
            for name,(fd,identity) in identities.items():
                if _identity(os.fstat(fd))!=identity or _identity(_at(lease,name))!=identity:raise ValueError()
            lease._check_directory()
            if lease._read()!=(record,digest):raise ValueError()
            packet=_inspection_packet(lease,record,digest,lock_identity,identities,recovery,maintenance=maintenance,
                                      catalog_sha=catalog_sha,inputs_sha=inputs_sha,reviewed_planning=reviewed_planning)
            if reviewed_planning:
                packet['reviewed_planning_policy'] = result
            elif canvas_retention:
                packet['canvas_retention_policy'] = result
            else:
                packet['compatibility'] = result
                if memory_only:
                    packet['memory_only_policy'] = memory_policy
            yield packet
            return
    except Exception:
        pass
    raise RuntimeFault('state-preflight-unavailable') from None


@contextmanager
def hold_closed_pair(lease, catalog_bytes):
    with _hold_closed_pair(lease,catalog_bytes,memory_only=False) as result:
        yield result


@contextmanager
def hold_memory_pair(lease, catalog_bytes):
    """Fresh fixed-policy semantic check, broker flock held through caller action."""
    with _hold_closed_pair(lease,catalog_bytes,memory_only=True) as result:
        yield result


@contextmanager
def hold_canvas_retention_pair(lease, catalog_bytes):
    """Inspect a closed Canvas retention store and hold the existing broker lock."""
    with _hold_closed_pair(lease, catalog_bytes, memory_only=False, canvas_retention=True) as result:
        yield result


@contextmanager
def hold_reviewed_planning_pair(lease, catalog_bytes, catalog_sha, inputs_sha):
    """Inspect retained planning with caller-trusted build pins under the broker lock."""
    with _hold_closed_pair(lease, catalog_bytes, memory_only=False,
                           reviewed_planning_pins=(catalog_sha, inputs_sha)) as result:
        yield result


def inspect_closed_pair(lease, catalog_bytes):
    """Point-in-time wrapper; the broker lock closes before the caller receives it."""
    with hold_closed_pair(lease,catalog_bytes) as result:
        return result


@contextmanager
def _hold_maintenance_pair(lease, catalog_bytes):
    """Private read-only maintenance mode; never usable by ordinary reopen."""
    with _hold_closed_pair(lease,catalog_bytes,memory_only=False,maintenance=True) as result:
        yield result

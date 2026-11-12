"""Operator-only state-review/lease journal; fresh runtime wiring is a candidate.

Only two reserved metadata files are read; no database/note/credential/history
inspection. Advisory locks and owner bits do not authenticate a same-user writer.
ACTIVE needs separately scoped maintenance; quarantined is not child-exit proof.
No PID is trusted or killed.
The caller must record active BEFORE spawn and clean ONLY after owned reaping.
"""
import fcntl,hashlib,json,os,re,stat,sys,uuid
from pathlib import Path
from .owned_runtime import _canonical_directory
from imperium.runtime import RuntimeFault

MARKER='.imperium-owned-state.json'
LOCK='.imperium-owned-state.lock'
FIELDS={'profile','state_id','revision_id','release_record_sha256','state_path','device','inode','uid','phase','generation'}

def _unique(pairs):
    value={}
    for k,v in pairs:
        if k in value:raise ValueError()
        value[k]=v
    return value

def _sync(fd):
    os.fsync(fd)
    if sys.platform=='darwin':fcntl.fcntl(fd,fcntl.F_FULLFSYNC)

def _file(info):
    return stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1

def _identity(info):return tuple(getattr(info,k) for k in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_uid','st_mode','st_nlink'))

class StateLease:
    def __init__(self,path,release_record_sha256):
        self.path=Path(path)
        if (not self.path.is_absolute() or str(self.path)!=str(path) or '..' in self.path.parts
                or not 1<=len(str(self.path).encode('utf-8'))<=4096 or any(ord(c)<32 or ord(c)==127 for c in str(self.path))
                or type(release_record_sha256) is not str or re.fullmatch('[0-9a-f]{64}',release_record_sha256) is None):raise ValueError()
        self.release_sha=release_record_sha256;self._directory=None;self._lock=None;self._record=None;self._digest=None;self._poisoned=False
        self._maintenance=False;self._maintenance_started=False

    def __enter__(self):return self

    def __exit__(self,*error):self.close()

    def _check_directory(self):
        info=os.fstat(self._directory);at=self.path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o700
                or not stat.S_ISDIR(at.st_mode) or (info.st_dev,info.st_ino)!=(at.st_dev,at.st_ino)):raise ValueError()
        if self._lock is not None:
            held=os.fstat(self._lock);at_lock=os.stat(LOCK,dir_fd=self._directory,follow_symlinks=False)
            if not _file(held) or held.st_size!=0 or _identity(held)!=_identity(at_lock):raise ValueError()
        return info

    def _acquire(self,create=False):
        if self._directory is not None or self._poisoned:raise ValueError()
        _canonical_directory(self.path.parent)
        self._directory=os.open(str(self.path),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        self._check_directory()
        flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
        if create:flags=os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_NONBLOCK
        self._lock=os.open(LOCK,flags,0o600,dir_fd=self._directory)
        info=os.fstat(self._lock)
        if not _file(info) or info.st_size!=0:raise ValueError()
        fcntl.flock(self._lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        at=os.stat(LOCK,dir_fd=self._directory,follow_symlinks=False)
        if _identity(at)!=_identity(info):raise ValueError()

    def _read(self):
        info=self._check_directory();fd=os.open(MARKER,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=self._directory)
        with os.fdopen(fd,'rb') as stream:
            before=os.fstat(stream.fileno())
            if not _file(before) or not 2<=before.st_size<=8192:raise ValueError()
            raw=stream.read(8193);after=os.fstat(stream.fileno())
            if len(raw)!=before.st_size or _identity(before)!=_identity(after):raise ValueError()
        record=json.loads(raw.decode('utf-8'),object_pairs_hook=_unique)
        if (type(record) is not dict or set(record)!=FIELDS or record['profile']!='owned-state-journal-v1'
                or record['release_record_sha256']!=self.release_sha or record['state_path']!=str(self.path)
                or record['phase'] not in ('clean','active','quarantined')
                or any(type(record[k]) is not int for k in ('device','inode','uid','generation'))
                or (record['device'],record['inode'],record['uid'])!=(info.st_dev,info.st_ino,os.getuid())
                or not 0<=record['generation']<=2147483647):raise ValueError()
        for key in ('state_id','revision_id'):
            if type(record[key]) is not str or str(uuid.UUID(record[key]))!=record[key]:raise ValueError()
        return record,hashlib.sha256(raw).hexdigest()

    def _ticket(self):return dict(self._record,marker_sha256=self._digest)

    def _write(self,record,initial=False):
        self._check_directory()
        if not initial:
            current,digest=self._read()
            if digest!=self._digest or current!=self._record:raise ValueError()
        raw=json.dumps(record,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
        if len(raw)>8192:raise ValueError()
        name=MARKER if initial else '.imperium-owned-state-tmp-'+str(uuid.uuid4())
        fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=self._directory)
        with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();_sync(stream.fileno())
        if not initial:
            # Current path/marker recheck immediately before the atomic replacement.
            self._check_directory()
            if self._read()[1]!=self._digest:raise ValueError()
            os.replace(name,MARKER,src_dir_fd=self._directory,dst_dir_fd=self._directory)
        _sync(self._directory)
        self._record,self._digest=self._read()
        if self._record!=record:raise ValueError()

    def create(self):
        if self._directory is not None or self._lock is not None or self._poisoned:raise RuntimeFault('owned-state-unavailable')
        attempted=False
        try:
            _canonical_directory(self.path.parent)
            if self.path.exists() or self.path.is_symlink():raise ValueError()
            attempted=True  # From immediately before mkdir, errors cannot claim no mutation.
            self.path.mkdir(mode=0o700)
            parent=os.open(str(self.path.parent),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try:_sync(parent)
            finally:os.close(parent)
            self._acquire(create=True);info=self._check_directory()
            record=dict(profile='owned-state-journal-v1',state_id=str(uuid.uuid4()),revision_id=str(uuid.uuid4()),release_record_sha256=self.release_sha,state_path=str(self.path),device=info.st_dev,inode=info.st_ino,uid=os.getuid(),phase='clean',generation=0)
            self._write(record,initial=True);return self._ticket()
        except BaseException as error:
            self._poisoned=attempted
            self.close()
            if not isinstance(error,Exception):raise
        raise RuntimeFault('owned-state-outcome-unknown' if attempted else 'owned-state-unavailable') from None

    def adopt(self,ticket):
        if self._directory is not None or self._lock is not None or self._poisoned:raise RuntimeFault('owned-state-unavailable')
        try:
            if type(ticket) is not dict or set(ticket)!=FIELDS|{'marker_sha256'}:raise ValueError()
            self._acquire();record,digest=self._read()
            expected=dict(record,marker_sha256=digest)
            if record['phase']!='clean' or any(type(ticket[k]) is not type(v) for k,v in expected.items()) or ticket!=expected:raise ValueError()
            self._record,self._digest=record,digest;return self._ticket()
        except BaseException as error:
            self.close()
            if not isinstance(error,Exception):raise
        raise RuntimeFault('owned-state-unavailable') from None

    def adopt_for_maintenance(self,ticket):
        """Acquire only an exact ACTIVE/quarantined ticket, without child proof.

        This never permits ordinary adoption or spawn. Caller independently
        authorizes the exact release/state and currently confirmed maintenance.
        Locks exclude cooperating owners/operations, not idle orphan children.
        """
        if self._directory is not None or self._lock is not None or self._poisoned:raise RuntimeFault('owned-state-unavailable')
        try:
            if type(ticket) is not dict or set(ticket)!=FIELDS|{'marker_sha256'}:raise ValueError()
            self._acquire();record,digest=self._read()
            expected=dict(record,marker_sha256=digest)
            if record['phase'] not in ('active','quarantined') or any(type(ticket[k]) is not type(v) for k,v in expected.items()) or ticket!=expected:raise ValueError()
            self._record,self._digest=record,digest;self._maintenance=True
            return self._ticket()
        except BaseException as error:
            self.close()
            if not isinstance(error,Exception):raise
        raise RuntimeFault('owned-state-unavailable') from None

    def begin_maintenance(self):
        if not self._maintenance or self._record is None or self._record['phase'] not in ('active','quarantined') or self._maintenance_started:raise RuntimeFault('owned-state-unavailable')
        ticket=self._transition('active')
        self._maintenance_started=True
        return ticket

    def finish_maintenance(self):
        # Caller must have committed/closed SQLite and post-verified closed files.
        # This asserts completed quarantine, NEVER absence/reaping of a child.
        if not self._maintenance or not self._maintenance_started or self._record is None or self._record['phase']!='active':raise RuntimeFault('owned-state-unavailable')
        ticket=self._transition('quarantined')
        self._maintenance_started=False
        return ticket

    def _transition(self,phase):
        if self._directory is None or self._record is None or self._poisoned:raise RuntimeFault('owned-state-unavailable')
        try:
            if self._record['generation']>=2147483647:raise ValueError()
            record=dict(self._record,phase=phase,generation=self._record['generation']+1,revision_id=str(uuid.uuid4()))
            self._write(record);return self._ticket()
        except BaseException as error:
            self._poisoned=True
            if not isinstance(error,Exception):raise
        raise RuntimeFault('owned-state-outcome-unknown') from None

    def mark_active(self):
        if self._maintenance or self._record is None or self._record['phase']!='clean':raise RuntimeFault('owned-state-unavailable')
        return self._transition('active')

    def mark_clean(self,*,owned_child_reaped):
        # This assertion is a caller obligation, NOT proof from a PID or journal.
        if self._maintenance or owned_child_reaped is not True or self._record is None or self._record['phase']!='active':raise RuntimeFault('owned-state-unavailable')
        return self._transition('clean')

    def close(self):
        lock,directory=self._lock,self._directory;self._lock=None;self._directory=None
        failed=False;interrupted=None
        for fd in (lock,directory):
            if fd is not None:
                try:os.close(fd)
                except BaseException as error:
                    failed=True
                    if not isinstance(error,Exception) and interrupted is None:interrupted=error
        if failed:
            self._poisoned=True
            # No blind retry: after close errors, descriptor reuse/release is uncertain.
            if interrupted is not None:raise interrupted
            raise RuntimeFault('owned-state-outcome-unknown') from None


def inspect_state(path,release_record_sha256):
    """Read only the reserved marker under a temporary advisory lock; never adopt."""
    lease=StateLease(path,release_record_sha256)
    try:
        lease._acquire();lease._record,lease._digest=lease._read();return lease._ticket()
    except Exception:pass
    finally:lease.close()
    raise RuntimeFault('owned-state-unavailable') from None

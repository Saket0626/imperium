"""Explicit operator helper; inert on import, never discovers or registers a host.

Caller must separately verify payload and obtain the specific installation grant.
Only nonsecret native-host manifests are accepted. Advisory directory locking and
last-byte/inode checks coordinate cooperating callers, NOT hostile same-user CAS.
Failures before a replace attempt are marked not-attempted (backup writes may
exist). From the replace attempt onward they are outcome-unknown; inspect known bytes,
never retry blindly. Backups are retained on failure. No connection config reads.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid

NAME = 'com.imperium.companion.json'
LIMIT = 8192


class SwapRefused(Exception):
    pass


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError()
        out[key] = value
    return out


def _manifest(data):
    if type(data) is not bytes or not 2 <= len(data) <= LIMIT:
        raise ValueError()
    value = json.loads(data.decode('utf-8'), object_pairs_hook=_unique)
    if type(value) is not dict or set(value) != {'name', 'description', 'path', 'type', 'allowed_origins'}:
        raise ValueError()
    if value['name'] != 'com.imperium.companion' or value['type'] != 'stdio':
        raise ValueError()
    if type(value['description']) is not str or not 1 <= len(value['description']) <= 256:
        raise ValueError()
    path = value['path']
    if type(path) is not str or not path.startswith('/') or str(Path(path)) != path or '..' in Path(path).parts:
        raise ValueError()
    if any(ord(c) < 32 or ord(c) == 127 for c in path + value['description']):
        raise ValueError()
    origins = value['allowed_origins']
    if type(origins) is not list or len(origins) != 1 or type(origins[0]) is not str:
        raise ValueError()
    if re.fullmatch(r'chrome-extension://[a-p]{32}/', origins[0]) is None:
        raise ValueError()
    return value


def _directory(path):
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError()
    fd = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError()
    except BaseException:
        os.close(fd)
        raise
    return fd


def _read(fd, name):
    item = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    try:
        info = os.fstat(item)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or not 2 <= info.st_size <= LIMIT):
            raise ValueError()
        data = os.read(item, LIMIT + 1)
        after = os.fstat(item)
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        if len(data) != info.st_size or identity(info) != identity(after):
            raise ValueError()
        return data, identity(info)
    finally:
        os.close(item)


def _sync(fd):
    os.fsync(fd)
    if sys.platform == 'darwin':
        # Fail closed if the stronger request is unavailable/unsupported. Even a
        # successful request is not a physical power-loss/drive guarantee.
        fcntl.fcntl(fd, fcntl.F_FULLFSYNC)


def _write(fd, name, data):
    item = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    with os.fdopen(item, 'wb') as stream:
        stream.write(data)
        stream.flush()
        _sync(stream.fileno())


def _replace(fd, expected, replacement, identity, attempt):
    temporary = '.imperium-swap-' + uuid.uuid4().hex
    try:
        _write(fd, temporary, replacement)
        current, current_identity = _read(fd, NAME)
        if current != expected or current_identity != identity:
            raise ValueError()
        attempt[0] = True
        os.replace(temporary, NAME, src_dir_fd=fd, dst_dir_fd=fd)
        _sync(fd)
    finally:
        try:
            os.unlink(temporary, dir_fd=fd)
        except FileNotFoundError:
            pass


def activate(registration, expected_original, replacement, backup_directory):
    """Back up exact known bytes, recheck, atomically replace. No default paths.

    The caller supplies independently reviewed original/replacement BYTES. The
    exclusive backup must be outside the registry. No payload validation or grant
    is implied by accepting these manifests. No host or server is executed.
    """
    fd = backup_fd = backup_parent_fd = None
    attempt, result = [False], None
    try:
        _manifest(expected_original)
        _manifest(replacement)
        if expected_original == replacement:
            raise ValueError()
        registration, backup = Path(registration), Path(backup_directory)
        if registration.name != NAME or registration != registration.parent / NAME:
            raise ValueError()
        fd = _directory(registration.parent)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current, identity = _read(fd, NAME)
        if current != expected_original:
            raise ValueError()
        if (not backup.is_absolute() or backup.parent.resolve(strict=True) != backup.parent
                or registration.parent == backup or registration.parent in backup.parents):
            raise ValueError()
        backup_parent_fd = _directory(backup.parent)
        os.mkdir(backup.name, mode=0o700, dir_fd=backup_parent_fd)
        _sync(backup_parent_fd)
        backup_fd = _directory(backup)
        _write(backup_fd, 'original.json', expected_original)
        _write(backup_fd, 'replacement.json', replacement)
        _sync(backup_fd)
        _sync(backup_parent_fd)
        _replace(fd, expected_original, replacement, identity, attempt)
        result = {'status': 'registration-replaced', 'original_sha256': _digest(expected_original),
                'replacement_sha256': _digest(replacement), 'backup_directory': str(backup)}
    except Exception:
        pass
    finally:
        for item in (backup_fd, backup_parent_fd, fd):
            if item is not None:
                try:
                    os.close(item)
                except OSError:
                    result = None
    if result is not None:
        return result
    reason = 'registration-swap-outcome-unknown' if attempt[0] else 'registration-swap-not-attempted'
    raise SwapRefused(reason) from None


def rollback(registration, backup_directory, original_sha256, replacement_sha256):
    """Restore exact backup ONLY while current bytes match the externally pinned new hash.

    Hash arguments must come from the reviewed plan, never from an untrusted
    backup. Backup bytes are never erased. This does not unload/stop software.
    """
    fd = backup_fd = backup_parent_fd = None
    attempt, result = [False], None
    try:
        for value in (original_sha256, replacement_sha256):
            if type(value) is not str or re.fullmatch('[0-9a-f]{64}', value) is None:
                raise ValueError()
        if original_sha256 == replacement_sha256:
            raise ValueError()
        registration = Path(registration)
        if registration.name != NAME:
            raise ValueError()
        backup_fd = _directory(backup_directory)
        original, _ = _read(backup_fd, 'original.json')
        replacement, _ = _read(backup_fd, 'replacement.json')
        _manifest(original)
        _manifest(replacement)
        if _digest(original) != original_sha256 or _digest(replacement) != replacement_sha256:
            raise ValueError()
        fd = _directory(registration.parent)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current, identity = _read(fd, NAME)
        if current != replacement:
            raise ValueError()
        _replace(fd, replacement, original, identity, attempt)
        result = {'status': 'registration-restored', 'original_sha256': original_sha256}
    except Exception:
        pass
    finally:
        for item in (backup_fd, fd):
            if item is not None:
                try:
                    os.close(item)
                except OSError:
                    result = None
    if result is not None:
        return result
    reason = 'registration-rollback-outcome-unknown' if attempt[0] else 'registration-rollback-not-attempted'
    raise SwapRefused(reason) from None

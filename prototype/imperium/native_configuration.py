"""Private fixed-path transport publication; no Chrome installation or secrets log.

Advisory flock orders cooperating publishers, not hostile same-user processes.
Directory descriptors anchor writes; all path components refuse symlinks.
"""
import fcntl
import json
import os
from pathlib import Path
import secrets
import stat
import threading

from .runtime import RuntimeFault
from .native_bridge_host import validate_configuration


def _regular_private(info):
    return stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1


def _directory(path):
    if type(path) is not str or not Path(path).is_absolute() or '..' in Path(path).parts:
        raise RuntimeFault('native-publish-directory')
    parts = Path(path).parts[1:]
    project = Path(__file__).resolve().parents[2]
    if Path(path) == project or project in Path(path).parents:
        raise RuntimeFault('native-publish-project-directory')
    if not parts:
        raise RuntimeFault('native-publish-directory')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for index, part in enumerate(parts):
            if index == len(parts) - 1:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            if stat.S_IMODE(info.st_mode) & 0o022 and not info.st_mode & stat.S_ISVTX:
                raise RuntimeFault('native-publish-directory')
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise RuntimeFault('native-publish-directory')
        return fd
    except BaseException:
        os.close(fd)
        raise


def _encoded(config):
    try:
        validate_configuration(config, config.get('origin') if type(config) is dict else None)
    except RuntimeFault:
        raise RuntimeFault('native-publish-config') from None
    raw = json.dumps(config, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    if len(raw) > 4096:
        raise RuntimeFault('native-publish-config')
    return raw


class PublishedConfiguration:
    def __init__(self, directory):
        self._mutex = threading.RLock()
        self.path = str(Path(directory) / 'connection.json')
        self._directory_fd = None
        self._lock_fd = None
        self._published = None
        try:
            self._directory_fd = _directory(directory)
            self._lock_fd = os.open('publisher.lock', os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                                    0o600, dir_fd=self._directory_fd)
            if not _regular_private(os.fstat(self._lock_fd)):
                raise RuntimeFault('native-publish-lock')
            fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self.close()
            raise

    def publish(self, config):
        with self._mutex:
            return self._publish(config)

    def _publish(self, config):
        if self._lock_fd is None:
            raise RuntimeFault('native-publish-closed')
        raw = _encoded(config)
        try:
            old = os.stat('connection.json', dir_fd=self._directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            old = None
        if old is not None and not _regular_private(old):
            raise RuntimeFault('native-publish-config-file')
        name = '.connection-' + secrets.token_hex(16)
        fd = None
        created = False
        try:
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=self._directory_fd)
            created = True
            offset = 0
            while offset < len(raw):
                count = os.write(fd, raw[offset:])
                if count <= 0:
                    raise RuntimeFault('native-publish-write')
                offset += count
            os.fsync(fd)
            info = os.fstat(fd)
            os.replace(name, 'connection.json', src_dir_fd=self._directory_fd, dst_dir_fd=self._directory_fd)
            self._published = (info.st_dev, info.st_ino)
            os.fsync(self._directory_fd)
        finally:
            if fd is not None:
                os.close(fd)
            if created:
                try:
                    os.unlink(name, dir_fd=self._directory_fd)
                except FileNotFoundError:
                    pass

    def close(self):
        with self._mutex:
            return self._close()

    def _close(self):
        directory, lock = self._directory_fd, self._lock_fd
        self._directory_fd = self._lock_fd = None
        try:
            if directory is not None and self._published is not None:
                try:
                    info = os.stat('connection.json', dir_fd=directory, follow_symlinks=False)
                    if (info.st_dev, info.st_ino) == self._published and _regular_private(info):
                        os.unlink('connection.json', dir_fd=directory)
                except FileNotFoundError:
                    pass
        finally:
            self._published = None
            if lock is not None:
                os.close(lock)
            if directory is not None:
                os.close(directory)

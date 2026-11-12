"""Read one named synthetic text fixture through a directory descriptor.

The directory argument is the caller's explicit fixture location. It is not a
search root, and opening it is not an operating-system containment boundary.
The spelling is used as given: a trailing slash or a "." or ".." component is
refused before open. Exactly "/" stays valid. This does not reject a symlink
among earlier components; those ancestors are trusted configuration.
O_NOFOLLOW does not stop a hard link, so a link count other than one is refused.
A stable device, inode, size, link count, timestamp, and hash do not prove that
a hostile writer left one coherent file. The size limit bounds bytes, not time.
This is not a private-file snapshot and not a security sandbox.

This module does not call the broker. The broker must check the source grant
and the current store before calling here, and recheck both before commit,
while it holds the cooperating ownership lock.
"""

from __future__ import annotations

from dataclasses import dataclass
import errno
import hashlib
import os
import stat


COHERENCE = "metadata-stable-read; no writer coordination"
_NAME_BYTES = 120
_MAX_LIMIT = 65536
_OPEN_DIR_FD = os.open in os.supports_dir_fd
_LSTAT_DIR_FD = os.lstat in os.supports_dir_fd
_STAT_DIR_FD = os.stat in os.supports_dir_fd
_STAT_NOFOLLOW = os.stat in os.supports_follow_symlinks


class FixtureReadError(Exception):
    """Bounded reason. The message never includes a path or file bytes."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class FileIdentity:
    device: int
    inode: int
    size: int
    mtime_ns: int
    ctime_ns: int
    nlink: int


@dataclass(frozen=True)
class FixtureSnapshot:
    content: bytes
    sha256: str
    file_identity: FileIdentity
    coherence: str


def read_fixture(directory, name, limit=65536):
    """Return the raw bytes of one basename in directory.

    limit is the maximum accepted file size. The read stops at limit + 1 so a
    file that grew past the limit is refused without copying an unbounded body.
    """
    bound = _limit(limit)
    basename = _basename(name)
    directory = _directory(directory)
    root_flags, file_flags = _required_flags()
    root_fd = None
    file_fd = None
    try:
        try:
            root_fd = os.open(directory, root_flags)
        except OSError as error:
            _root_failed(error, directory)
        except (TypeError, ValueError, UnicodeError):
            raise FixtureReadError("unavailable") from None
        try:
            file_fd = os.open(basename, file_flags, dir_fd=root_fd)
        except OSError as error:
            _file_failed(error)
        before = _fstat_regular(file_fd, bound)
        if _link_count(before) != 1:
            raise FixtureReadError("changed")
        content = _read_bounded(file_fd, before.st_size, bound)
        after = _fstat_regular(file_fd, bound)
        named = _named_lstat(root_fd, basename)
        if _link_count(named) > 1:
            raise FixtureReadError("hard-link")
        if (
            _link_count(after) != 1
            or _identity(after) != _identity(before)
            or _identity(named) != _identity(after)
            or len(content) != before.st_size
        ):
            raise FixtureReadError("changed")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            raise FixtureReadError("invalid-utf8") from None
        return FixtureSnapshot(
            content=content,
            sha256=hashlib.sha256(content).hexdigest(),
            file_identity=_identity(after),
            coherence=COHERENCE,
        )
    finally:
        _close(file_fd)
        _close(root_fd)


def _limit(limit):
    if type(limit) is not int or not 1 <= limit <= _MAX_LIMIT:
        raise FixtureReadError("limit")
    return limit


def _directory(directory):
    """Accept one path-like directory argument and drop interpreter path errors.

    os.fspath and os.open raise TypeError, ValueError, or UnicodeError for
    None, a non-path, an embedded null, or a surrogate. Those messages can
    carry the argument. Callers only see unavailable.
    """
    try:
        path = os.fspath(directory)
    except (TypeError, ValueError):
        raise FixtureReadError("unavailable") from None
    if isinstance(path, str):
        try:
            encoded = os.fsencode(path)
        except (UnicodeError, ValueError):
            raise FixtureReadError("unavailable") from None
    elif isinstance(path, bytes):
        encoded = path
    else:
        raise FixtureReadError("unavailable")
    if b"\x00" in encoded:
        raise FixtureReadError("unavailable")
    _directory_spelling(path)
    return path


def _directory_spelling(path):
    """Refuse spellings that would make open resolve a different final target.

    Installed open(2) applies O_NOFOLLOW to the final target only. A trailing
    slash, an empty component, or a final "." makes that target the directory
    reached through a symlink. ".." is refused rather than rewritten.
    """
    if isinstance(path, str):
        slash, dot, dotdot, root, empty = "/", ".", "..", "/", ""
    else:
        slash, dot, dotdot, root, empty = b"/", b".", b"..", b"/", b""
    if path == root:
        return
    if path.endswith(slash):
        raise FixtureReadError("noncanonical")
    for index, part in enumerate(path.split(slash)):
        if part in {dot, dotdot} or (part == empty and index != 0):
            raise FixtureReadError("noncanonical")


def _basename(name):
    if isinstance(name, bytes):
        try:
            text = name.decode("utf-8")
        except UnicodeDecodeError:
            raise FixtureReadError("not-basename") from None
    elif isinstance(name, str):
        text = name
    else:
        raise FixtureReadError("not-basename")
    try:
        raw = text.encode("utf-8")
    except UnicodeEncodeError:
        raise FixtureReadError("not-basename") from None
    if not raw or len(raw) > _NAME_BYTES or text in {".", ".."}:
        raise FixtureReadError("not-basename")
    if "/" in text or "\\" in text or "\x00" in text or os.path.isabs(text):
        raise FixtureReadError("not-basename")
    return text


def _required_flags():
    names = ("O_DIRECTORY", "O_NOFOLLOW", "O_CLOEXEC", "O_NONBLOCK", "O_RDONLY")
    if any(not hasattr(os, name) for name in names) or not _OPEN_DIR_FD:
        raise FixtureReadError("unsupported")
    if not _LSTAT_DIR_FD and not (_STAT_DIR_FD and _STAT_NOFOLLOW):
        raise FixtureReadError("unsupported")
    root_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    file_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    return root_flags, file_flags


def _root_failed(error, directory):
    if error.errno in {errno.ELOOP, errno.ENOTDIR}:
        try:
            info = os.lstat(directory)
        except (OSError, TypeError, ValueError, UnicodeError):
            raise FixtureReadError("unavailable") from None
        if stat.S_ISLNK(info.st_mode):
            raise FixtureReadError("symlink") from None
        raise FixtureReadError("not-directory") from None
    raise FixtureReadError("unavailable") from None


def _file_failed(error):
    if error.errno == errno.ELOOP:
        raise FixtureReadError("symlink") from None
    if error.errno == errno.ENXIO:
        raise FixtureReadError("not-regular") from None
    raise FixtureReadError("unavailable") from None


def _fstat_regular(fd, limit):
    try:
        info = os.fstat(fd)
    except OSError:
        raise FixtureReadError("unavailable") from None
    if not stat.S_ISREG(info.st_mode):
        raise FixtureReadError("not-regular")
    if _link_count(info) > 1:
        raise FixtureReadError("hard-link")
    if info.st_size > limit:
        raise FixtureReadError("oversize")
    return info


def _read_bounded(fd, size, limit):
    if size > limit:
        raise FixtureReadError("oversize")
    chunks = []
    remaining = limit + 1
    while remaining > 0:
        try:
            block = os.read(fd, remaining)
        except OSError:
            raise FixtureReadError("unavailable") from None
        if not block:
            break
        chunks.append(block)
        remaining -= len(block)
    content = b"".join(chunks)
    if len(content) > limit:
        raise FixtureReadError("oversize")
    return content


def _named_lstat(root_fd, name):
    """Identity of the directory entry without following a symlink.

    Installed Python 3.9 does not list os.lstat in os.supports_dir_fd.
    os.stat with follow_symlinks False is the supported directory-descriptor
    form of lstat there. Python 3.14 lists os.lstat itself.
    """
    try:
        if _LSTAT_DIR_FD:
            return os.lstat(name, dir_fd=root_fd)
        return os.stat(name, dir_fd=root_fd, follow_symlinks=False)
    except OSError:
        raise FixtureReadError("changed") from None


def _link_count(info):
    """Return st_nlink. A count above one is a hard link O_NOFOLLOW does not stop."""
    nlink = getattr(info, "st_nlink", None)
    if type(nlink) is not int:
        raise FixtureReadError("unsupported")
    return nlink


def _identity(info):
    return FileIdentity(
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
        info.st_nlink,
    )


def _close(fd):
    if fd is None:
        return
    try:
        os.close(fd)
    except OSError:
        return

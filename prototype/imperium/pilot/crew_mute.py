"""Private local stop request, readable without opening the conversation journal."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
import secrets
import sys
from tempfile import NamedTemporaryFile
import time


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    _kernel.CreateFileW.restype = wintypes.HANDLE
    _kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    _kernel.CloseHandle.restype = wintypes.BOOL
    _kernel.ReadFile.argtypes = (
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    )
    _kernel.ReadFile.restype = wintypes.BOOL
    _kernel.SetFileInformationByHandle.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    _kernel.SetFileInformationByHandle.restype = wintypes.BOOL

    _GENERIC_READ = 0x80000000
    _DELETE = 0x10000
    _SHARE_READ_DELETE = 0x05
    _OPEN_EXISTING = 3
    _FILE_ATTRIBUTE_NORMAL = 0x80
    _FILE_RENAME_INFO_EX = 22
    _REPLACE_OPEN_TARGET = 0x01 | 0x02  # REPLACE_IF_EXISTS | POSIX_SEMANTICS

    class _RenameInfo(ctypes.Structure):
        _fields_ = (
            ("flags", wintypes.DWORD),
            ("directory", wintypes.HANDLE),
            ("name_length", wintypes.DWORD),
            ("name", wintypes.WCHAR * 1),
        )

    @contextmanager
    def _signal_handle(path, access):
        handle = _kernel.CreateFileW(
            str(path), access, _SHARE_READ_DELETE, None, _OPEN_EXISTING, _FILE_ATTRIBUTE_NORMAL, None
        )
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield handle
        finally:
            _kernel.CloseHandle(handle)

    def _windows_read(path):
        # A reader holding the old file can finish while the new name is published.
        with _signal_handle(path, _GENERIC_READ) as handle:
            buffer = ctypes.create_string_buffer(33)
            count = wintypes.DWORD()
            if not _kernel.ReadFile(handle, buffer, len(buffer), ctypes.byref(count), None):
                raise ctypes.WinError(ctypes.get_last_error())
            return buffer.raw[: count.value]

    def _windows_replace(source, target):
        name = os.path.abspath(target).encode("utf-16-le", errors="surrogatepass")
        offset = _RenameInfo.name.offset
        buffer = ctypes.create_string_buffer(offset + len(name) + 2)
        info = _RenameInfo.from_buffer(buffer)
        info.flags = _REPLACE_OPEN_TARGET
        info.name_length = len(name)
        ctypes.memmove(ctypes.addressof(buffer) + offset, name, len(name))
        with _signal_handle(source, _DELETE) as handle:
            if _kernel.SetFileInformationByHandle(handle, _FILE_RENAME_INFO_EX, buffer, len(buffer)):
                return
            error = ctypes.get_last_error()
        if error not in {1, 50, 87, 120}:  # Filesystem or Windows version lacks the rename mode.
            raise ctypes.WinError(error)
        os.replace(source, target)


def request_path(database):
    return Path(database).with_suffix(".crew-mute")


def read_request(path):
    try:
        if sys.platform == "win32":
            record = _windows_read(path)
        else:
            with path.open("rb") as handle:
                record = handle.read(33)
    except FileNotFoundError:
        return None
    if re.fullmatch(rb"[0-9a-f]{32}", record) is None:
        raise ValueError("crew-mute-signal-invalid")
    return record.decode("ascii")


def publish_request(path):
    """Atomically replace the request in the crew profile's private directory."""
    token = secrets.token_hex(16)
    with NamedTemporaryFile(dir=path.parent, prefix=".crew-mute-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(token.encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        replace = _windows_replace if sys.platform == "win32" else os.replace
        # Another Windows process can deny replacement by holding a nonsharing handle.
        for delay in (0.005, 0.015, 0.03):
            try:
                replace(temporary, path)
                return
            except PermissionError:
                time.sleep(delay)
        replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)

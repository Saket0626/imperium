"""Uninstalled native-host entry point. Framed stdio only, no diagnostic payloads.

Config is explicitly supplied by a future reviewed launcher, never by an
extension message. Does not register itself, connect accounts or request TCC.
"""
import json
import os
from pathlib import Path
import re
import select
import stat
import sys
import time

from .browser_bridge import encode_frame, read_frame
from .native_bridge_service import NativeClient, FRAME_SECONDS
from .runtime import RuntimeFault


class DeadlinePipe:
    def __init__(self, read_fd, write_fd, seconds=FRAME_SECONDS):
        self.read_fd, self.write_fd, self.seconds = read_fd, write_fd, seconds
        self.deadline = 0
        self._original = [(fd, os.get_blocking(fd)) for fd in dict.fromkeys((read_fd, write_fd))]
        try:
            for fd, _ in self._original:
                os.set_blocking(fd, False)
        except BaseException:
            self.close()
            raise

    def close(self):
        original, self._original = self._original, []
        for fd, blocking in original:
            try:
                os.set_blocking(fd, blocking)
            except OSError:
                pass

    def read(self, size):
        while True:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.read_fd], [], [], remaining)[0]:
                raise RuntimeFault('native-stdio-timeout')
            try:
                return os.read(self.read_fd, size)
            except BlockingIOError:
                continue

    def receive(self):
        self.deadline = time.monotonic() + self.seconds
        return read_frame(self)

    def send(self, message):
        data, offset = encode_frame(message), 0
        deadline = time.monotonic() + self.seconds
        while offset < len(data):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([], [self.write_fd], [], remaining)[1]:
                raise RuntimeFault('native-stdio-timeout')
            try:
                count = os.write(self.write_fd, data[offset:])
            except BlockingIOError:
                continue
            if count <= 0:
                raise RuntimeFault('native-stdio-write')
            offset += count


def load_configuration(path, origin):
    if type(path) is not str or not Path(path).is_absolute():
        raise RuntimeFault('native-configuration')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 4096:
            raise RuntimeFault('native-configuration')
        raw = source.read(4097)
        if len(raw) > 4096:
            raise RuntimeFault('native-configuration')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate')
            result[key] = value
        return result
    config = json.loads(raw.decode('utf-8'), object_pairs_hook=pairs)
    return validate_configuration(config, origin)


def validate_configuration(config, origin):
    if type(config) is not dict or set(config) != {'socket', 'token', 'origin'} or any(type(config[k]) is not str for k in config):
        raise RuntimeFault('native-configuration')
    if not re.fullmatch('[0-9a-f]{64}', config['token']) or not Path(config['socket']).is_absolute() or '\x00' in config['socket']:
        raise RuntimeFault('native-configuration')
    if not re.fullmatch('chrome-extension://[a-p]{32}/', config['origin']):
        raise RuntimeFault('native-configuration')
    # Docs show argv origin both without slash and manifest origin with slash.
    # Only these two exact spellings for the configured id are accepted.
    if type(origin) is not str or origin not in (config['origin'], config['origin'][:-1]):
        raise RuntimeFault('native-origin')
    return config


def relay(config, frames):
    client = NativeClient(config, config['origin'])
    try:
        while True:
            message = frames.receive()
            if message is None:
                return
            frames.send(client.exchange(message))
    finally:
        client.close()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 3 or args[0] != '--config':
        return 2
    frames = None
    try:
        config = load_configuration(args[1], args[2])
        frames = DeadlinePipe(0, 1)
        relay(config, frames)
        return 0
    except (Exception, KeyboardInterrupt):
        # No traceback or OS/path/token/source diagnostics to Chrome or stderr.
        return 1
    finally:
        if frames is not None:
            frames.close()


if __name__ == '__main__':
    raise SystemExit(main())

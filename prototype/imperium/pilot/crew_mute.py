"""Private local stop request, readable without opening the conversation journal."""

import os
from pathlib import Path
import re
import secrets
from tempfile import NamedTemporaryFile
import time


def request_path(database):
    return Path(database).with_suffix(".crew-mute")


def read_request(path):
    try:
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
        # On Windows, a reader can hold the old destination open during rename.
        for delay in (0.005, 0.015, 0.03):
            try:
                os.replace(temporary, path)
                return
            except PermissionError:
                time.sleep(delay)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)

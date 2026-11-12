"""Exact retained-state policy for disposable tests only."""
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from imperium import source_release
from tools import build_native_shell, state_preflight

ROOT = Path(__file__).resolve().parents[1]


def payload_policy():
    """Pin the source fixture independently of any candidate release record."""
    groups = {'imperium': source_release.PYTHON_FILES, 'ui': source_release.UI_FILES,
              'fixtures': source_release.FIXTURE_FILES, 'chrome_extension': source_release.EXTENSION_FILES}
    pins = {f'{directory}/{name}': hashlib.sha256((ROOT/directory/name).read_bytes()).hexdigest()
            for directory, names in groups.items() for name in names}
    return (json.dumps({'profile': 'imperium-retained-payload-policy-v1',
                        'payload_sha256': pins}, sort_keys=True, indent=2)+'\n').encode()


def activate(test, temporary_root):
    policy = Path(temporary_root)/'synthetic-retained-policy.json'
    raw = payload_policy()
    with policy.open('xb') as stream:
        stream.write(raw)
    with_test_policy = patch.multiple(state_preflight, PAYLOAD_POLICY_FILE=str(policy),
                                      PAYLOAD_POLICY_SHA=hashlib.sha256(raw).hexdigest())
    with_test_policy.start()
    test.addCleanup(with_test_policy.stop)


def fixture_source_pins():
    """Snapshot checkout inputs for disposable runtime tests only."""
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in build_native_shell.SOURCE_FILES}


def build_fixture_app(destination, release, record_sha, state, source_pins):
    """Package a separate synthetic policy without mutating product inputs."""
    temporary_root = Path(destination).parent
    copied = temporary_root/'synthetic-controller-inputs'
    copied.mkdir(mode=0o700)
    raw = payload_policy()
    policy_path = state_preflight.PAYLOAD_POLICY_FILE
    old_sha = state_preflight.PAYLOAD_POLICY_SHA
    new_sha = hashlib.sha256(raw).hexdigest()
    pins = {}
    for name in build_native_shell.SOURCE_FILES:
        data = (ROOT/name).read_bytes()
        if hashlib.sha256(data).hexdigest() != source_pins[name]:
            raise AssertionError(f"synthetic controller source pin drift: {name}")
        if name == policy_path:
            data = raw
        elif name == 'tools/state_preflight.py':
            if data.count(old_sha.encode()) != 1:
                raise AssertionError('synthetic policy substitution must have one exact target')
            data = data.replace(old_sha.encode(), new_sha.encode())
        target = copied/name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o600)
        pins[name] = hashlib.sha256(data).hexdigest()
    with patch.object(build_native_shell, 'ROOT', copied):
        return build_native_shell.build(destination, release, record_sha, state, pins)

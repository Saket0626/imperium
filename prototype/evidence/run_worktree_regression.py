"""Run the local prototype suite by qualified module name with source checks.

Use an existing interpreter with -I -S -B -W error::ResourceWarning.
This checks a mutable worktree candidate. It does not attest a signed release,
change historical acceptance records, or run a live-provider acceptance flow.
"""
import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ('imperium', 'tools', 'tests', 'ui', 'native_app', 'chrome_extension', 'fixtures')
SOURCE_SUFFIXES = frozenset(('.py', '.js', '.html', '.css', '.m', '.h', '.json', '.txt', '.ics'))
# These files support the tests directly. Other evidence is outside the inventory.
EVIDENCE_INPUTS = (
    'CanvasAssignmentLifecycleNativeProbe.m', 'CanvasAssignmentSaveNativeProbe.m',
    'PDFPackageProbe.m', 'PDFTextClientProbe.m', 'PDFTextEntitlementProbe.m',
    'PDFTextTransferProbe.m', 'PDFWorkerLimitsProbe.m',
    'canvas-assignment-native-retention-payload-policy.json', 'canvas-auth-v6-payload-policy.json',
    'canvas-file-worker-package-inputs.json', 'canvas-pdf-parser-synthetic.pdf',
    'pdf-native-owner-adoption-candidate-inputs.json', 'pdf-xpc-source-inputs.json',
    'run_gmail_label_native_review.py', 'runtime-files.json',
    'schema_constructor_matrix.py', 'state-schema-catalog-canvas-auth-v639.json',
)



def fingerprints():
    runner = Path(__file__).resolve()
    result = {str(runner.relative_to(ROOT)): hashlib.sha256(runner.read_bytes()).hexdigest()}
    for name in EVIDENCE_INPUTS:
        path = ROOT / 'evidence' / name
        if path.is_symlink():
            raise RuntimeError('Unexpected symlink in test evidence input')
        if path.is_file():
            result[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    for directory in SOURCE_DIRS:
        for path in sorted((ROOT / directory).rglob('*')):
            if '__pycache__' in path.parts or path.suffix not in SOURCE_SUFFIXES:
                continue
            if path.is_symlink():
                raise RuntimeError('Unexpected symlink in worktree verification inputs')
            if path.is_file():
                result[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collect-only', action='store_true')
    parser.add_argument('--module', action='append', default=[], metavar='TEST_MODULE',
                        help='Select a test_*.py module by its stem. Repeat for focused verification.')
    parser.add_argument('--disposable-native-test-pins', action='store_true',
                        help='Use current bytes for the disposable native test fixture only. This is not release review.')
    args = parser.parse_args()
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        parser.error('Use -I -S -B for the local verification interpreter.')
    sys.path.insert(0, str(ROOT))
    before = fingerprints()
    names = {path.stem for path in (ROOT / 'tests').glob('test_*.py')}
    if any(name not in names for name in args.module) or len(set(args.module)) != len(args.module):
        parser.error('Select distinct existing test modules by filename stem.')
    modules = ['tests.' + name for name in sorted(args.module or names)]
    mode = 'focused' if args.module else 'full'
    loader = unittest.TestLoader()
    try:
        suite = loader.loadTestsFromNames(modules)
    except Exception as error:
        print(f'{type(error).__name__}: {error}', file=sys.stderr)
        raise SystemExit('Collection failed. No tests executed.') from None
    if loader.errors:
        for error in loader.errors:
            print(error, file=sys.stderr)
        raise SystemExit('Collection failed. No tests executed.')
    collected = [case.id() for case in cases(suite)]
    if not collected or len(collected) != len(set(collected)):
        raise SystemExit('Collection was empty or contained duplicate test IDs.')
    pin_fixture = nullcontext()
    if args.disposable_native_test_pins:
        from tests import test_native_build
        from tools import build_native_shell
        disposable = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                      for name in build_native_shell.SOURCE_FILES}
        pin_fixture = patch.object(test_native_build, 'pins', disposable.copy)
    stable = before == fingerprints()
    print(json.dumps(dict(native_test_pins='disposable-current-bytes' if args.disposable_native_test_pins
                                           else 'historical-reviewed-fixture',
                          python=sys.version.split()[0], mode=mode, modules=len(modules),
                          collected=len(collected), input_hashes=len(before),
                          input_inventory_sha256=hashlib.sha256(
                              json.dumps(before, sort_keys=True).encode('utf-8')).hexdigest(),
                          source_stable=stable)),
          flush=True)
    if not stable or args.collect_only:
        return 0 if stable else 1
    started_utc = datetime.now(timezone.utc)
    started = time.monotonic()
    with pin_fixture:
        result = unittest.TextTestRunner().run(suite)
    seconds = time.monotonic() - started
    ended_utc = datetime.now(timezone.utc)
    stable = before == fingerprints()
    print(json.dumps(dict(tests_run=result.testsRun, failures=len(result.failures),
                          errors=len(result.errors), skipped=len(result.skipped),
                          expected_failures=len(result.expectedFailures),
                          unexpected_successes=len(result.unexpectedSuccesses),
                          started_utc=started_utc.isoformat(timespec='seconds'),
                          ended_utc=ended_utc.isoformat(timespec='seconds'),
                          seconds=round(seconds, 3),
                          wall_seconds=round((ended_utc - started_utc).total_seconds(), 3),
                          source_stable=stable)))
    return 0 if (stable and result.wasSuccessful() and not result.skipped and
                 not result.expectedFailures and result.testsRun == len(collected)) else 1


if __name__ == '__main__':
    sys.exit(main())

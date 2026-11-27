"""Warm lease liveness: bounded heartbeat observation, no new authority."""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from imperium.pilot import studio_warm_model as warm
from imperium.pilot.supervision import RuntimeLock
import test_pilot_studio_warm_model as fixtures


INSTANCE = "1" * 32
RECIPE = "2" * 64
LEASE = "3" * 32


def status(**changes):
    return {
        "active": True,
        "fresh": True,
        "phase": "leased",
        "instance": INSTANCE,
        "recipe": RECIPE,
        "lease_id": LEASE,
        "port": 12345,
        "updated_at": 999.0,
        "expires_at": 1200.0,
        "lease_expires_at": 1100.0,
        "last_released": None,
    } | changes


def unavailable(reason="status-read-transient", *, active=True):
    return {"active": active, "fresh": False, "phase": "unavailable", "reason": reason}


class WarmLivenessTests(unittest.TestCase):
    def gate(self, **changes):
        return warm._LeaseLiveness(status(**changes), wall=1000.0, monotonic=10.0)

    def observe(self, gate, sample, wall, monotonic):
        return gate.observe(sample, wall=wall, monotonic=monotonic)

    def test_transient_reads_never_extend_original_heartbeat_and_terminal_is_latched(self):
        gate = self.gate()
        self.assertEqual(gate.heartbeat_deadline, 14.0)
        self.assertTrue(self.observe(gate, unavailable(), 1001, 11))
        self.assertEqual(
            gate.snapshot(),
            {
                "state": "degraded",
                "reason": "status-read-transient",
                "transient_observations": 1,
                "recoveries": 0,
            },
        )
        self.assertTrue(self.observe(gate, status(), 1002, 12))
        self.assertEqual(gate.heartbeat_deadline, 14.0)
        self.assertEqual(gate.snapshot()["recoveries"], 1)
        self.assertTrue(self.observe(gate, unavailable(), 1003.99, 13.99))
        self.assertFalse(self.observe(gate, unavailable(), 1004, 14))
        self.assertEqual(gate.snapshot()["reason"], "status-proof-expired")
        self.assertFalse(self.observe(gate, status(updated_at=1005), 1005, 15))
        self.assertEqual(gate.snapshot()["state"], "terminal")
        for private in (INSTANCE, RECIPE, LEASE, "12345"):
            self.assertNotIn(private, json.dumps(gate.snapshot()))

    def test_only_new_matching_fresh_heartbeat_can_renew_short_proof(self):
        gate = self.gate()
        self.assertTrue(self.observe(gate, unavailable(), 1001, 11))
        self.assertTrue(self.observe(gate, status(updated_at=1001.5), 1002, 12))
        self.assertEqual(gate.heartbeat_deadline, 16.5)
        self.assertEqual(gate.absolute_deadline, 110.0)
        self.assertTrue(self.observe(gate, unavailable(), 1006.4, 16.4))
        self.assertFalse(self.observe(gate, unavailable(), 1006.5, 16.5))
        self.assertEqual(gate.snapshot()["reason"], "status-proof-expired")

    def test_clock_rollback_and_same_descriptor_never_extend_monotonic_bound(self):
        gate = self.gate()
        self.assertTrue(self.observe(gate, status(), 999.5, 13))
        self.assertEqual(gate.heartbeat_deadline, 14.0)
        self.assertFalse(self.observe(gate, status(), 999.6, 14))
        self.assertEqual(gate.snapshot()["reason"], "heartbeat-stale")
        gate = self.gate()
        self.assertFalse(self.observe(gate, status(), 1000, 9.9))
        self.assertEqual(gate.snapshot()["reason"], "clock-invalid")

    def test_original_lease_and_host_expiration_cannot_be_rebound_or_extended(self):
        for changes in ({"lease_expires_at": 1101.0}, {"expires_at": 1201.0}):
            gate = self.gate()
            self.assertFalse(self.observe(gate, status(updated_at=1001, **changes), 1001, 11))
            self.assertEqual(gate.snapshot()["reason"], "lease-binding-changed")
        gate = self.gate(lease_expires_at=1002.0)
        self.assertTrue(self.observe(gate, status(updated_at=1001, lease_expires_at=1002), 1001, 11))
        self.assertFalse(self.observe(gate, unavailable(), 1001.1, 12))
        self.assertEqual(gate.snapshot()["reason"], "lease-expired")
        gate = self.gate(lease_expires_at=1002.0)
        self.assertFalse(self.observe(gate, unavailable(), 1002, 11))
        self.assertEqual(gate.snapshot()["reason"], "lease-expired")

    def test_fresh_phase_binding_or_known_failed_status_immediately_terminal(self):
        for sample, reason in (
            (status(phase="ready"), "lease-phase-changed"),
            (status(phase="resetting"), "lease-phase-changed"),
            (status(phase="loading"), "lease-phase-changed"),
            (status(instance="4" * 32), "lease-binding-changed"),
            (status(recipe="4" * 64), "lease-binding-changed"),
            (status(lease_id="4" * 32), "lease-binding-changed"),
            (status(port=12346), "lease-binding-changed"),
            (status(last_released=LEASE), "lease-binding-changed"),
            (status(updated_at=998), "heartbeat-regressed"),
            (status(updated_at=1002), "heartbeat-future"),
            (unavailable("host-inactive", active=False), "host-inactive"),
            (unavailable("host-lock-unavailable", active=False), "host-lock-unavailable"),
            (unavailable(active=False), "host-inactive"),
            (unavailable("status-invalid"), "status-invalid"),
            (unavailable("status-read-unavailable"), "status-read-unavailable"),
            (unavailable("heartbeat-stale"), "heartbeat-stale"),
            (unavailable("heartbeat-future"), "heartbeat-future"),
            (unavailable("host-unavailable"), "host-unavailable"),
        ):
            with self.subTest(reason=reason):
                gate = self.gate()
                self.assertTrue(self.observe(gate, unavailable(), 1000.5, 10.5))
                self.assertFalse(self.observe(gate, sample, 1001, 11))
                self.assertEqual(gate.snapshot()["reason"], reason)
                self.assertFalse(self.observe(gate, status(updated_at=1001), 1001.5, 11.5))

    def test_no_new_admission_from_missing_stale_or_contradictory_descriptor(self):
        for sample in (
            unavailable(),
            status(active=False),
            status(fresh=False),
            status(phase="ready"),
            status(last_released=LEASE),
            status(lease_expires_at=1000),
            status(updated_at=995),
        ):
            with self.subTest(phase=sample["phase"]):
                with self.assertRaisesRegex(warm.WarmModelError, "warm-model-join-invalid-status"):
                    warm._LeaseLiveness(sample, wall=1000, monotonic=10)

    def test_status_reader_keeps_read_miss_distinct_from_invalid_bytes_and_host_loss(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "status.json"
            self.assertEqual(warm.warm_status(root)["reason"], "host-inactive")
            lock = RuntimeLock(root / "supervisor.lock")
            self.assertTrue(lock.claim())
            try:
                self.assertEqual(warm.warm_status(root), unavailable())
                path.write_text('{"phase":"leased","phase":"ready"}', encoding="utf-8")
                self.assertEqual(warm.warm_status(root)["reason"], "status-invalid")
                path.write_bytes(b"x" * (warm.MAX_FILE + 1))
                self.assertEqual(warm.warm_status(root)["reason"], "status-invalid")
                path.unlink()
                path.mkdir()
                self.assertEqual(warm.warm_status(root)["reason"], "status-invalid")
                path.rmdir()
                persisted = {key: value for key, value in status().items() if key not in {"active", "fresh"}}
                warm._write(path, persisted)
                self.assertTrue(warm.warm_status(root, now=1000)["fresh"])
                self.assertEqual(warm.warm_status(root, now=998)["reason"], "heartbeat-future")
                self.assertEqual(warm.warm_status(root, now=1005)["reason"], "heartbeat-stale")
                warm._write(path, persisted | {"updated_at": 1100, "lease_expires_at": 1100})
                self.assertEqual(warm.warm_status(root, now=1100)["reason"], "lease-expired")
                with patch.object(
                    warm, "warm_host_active", side_effect=PermissionError("PRIVATE LOCK ERROR")
                ):
                    self.assertEqual(
                        warm.warm_status(root), unavailable("host-lock-unavailable", active=False)
                    )
            finally:
                lock.close()
            self.assertEqual(warm.warm_status(root)["reason"], "host-inactive")


@contextmanager
def deny_windows_status_sharing(path):
    """Hold the exact disposable status file with share mode zero briefly."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    invalid = ctypes.c_void_p(-1).value
    deadline = time.monotonic() + 0.5
    while True:
        handle = create(str(path), 0x80000000, 0, None, 3, 0x80, None)
        if handle not in (None, invalid):
            break
        if time.monotonic() >= deadline:
            raise AssertionError("could not acquire disposable exclusive Windows status handle")
        time.sleep(0.002)
    try:
        yield
    finally:
        kernel.CloseHandle(handle)


@unittest.skipUnless(sys.platform == "win32", "real Windows lock, DPAPI and file sharing")
class WarmLivenessWindowsFixtureTests(unittest.TestCase):
    def test_real_status_sharing_collision_does_not_exit_lease_or_interrupt_owned_gateway(self):
        folder = TemporaryDirectory(prefix="vance-warm-sharing-fixture-")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name) / "warm"
        host = fixtures.FakeWarmHost(root)
        self.addCleanup(host.close)
        lease = host.lease()
        self.addCleanup(lease.close, wait=False)
        self.assertIsNone(lease.poll())
        with deny_windows_status_sharing(root / "status.json"):
            # Real held Windows file handle makes the exact descriptor
            # temporarily unreadable, while the supervisor lock is held.
            reading = warm.warm_status(root)
            self.assertEqual(reading, unavailable())
            self.assertIsNone(lease.poll())
            self.assertEqual(lease.liveness_snapshot()["state"], "degraded")
        self.assertTrue(
            fixtures.until(lambda: lease.poll() is None and lease.liveness_snapshot()["state"] == "active")
        )
        self.assertEqual(lease.liveness_snapshot()["recoveries"], 1)
        self.assertGreaterEqual(lease.liveness_snapshot()["transient_observations"], 1)
        self.assertEqual(fixtures.request(lease.port, lease.key)[0], 200)
        self.assertEqual(host.native.erase_count, 0)
        self.assertTrue(lease.close())
        self.assertTrue(fixtures.closed(lease.port))
        self.assertEqual(host.native.erase_count, 1)
        self.assertFalse(fixtures.closed(host.native.port))

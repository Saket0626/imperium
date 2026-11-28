"""Compare pinned Pocket int8 default Rayon pool vs process-local two threads.

ABBA fresh sidecars; exact same voice/text/model/adapter. Only the owned
Pocket child's environment changes. Windows process/system CPU counters are
read-only. No global scheduler, affinity, model, browser, provider or audio
recording changes. This is a laboratory probe, not a runtime option.
"""

import argparse
from contextlib import ExitStack, contextmanager
import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
import os
from pathlib import Path
import threading
import time
from unittest.mock import patch

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.supervision import RuntimeLock
import probe_pocket_smoothness as pocket
import run_shared_voice_studio as studio


DEFAULT = "default4"
TWO = "explicit2"
# Fresh processes and mirrored literal order for the two adjacent pairs.
# Baseline is unmodified native default, not explicit RAYON_NUM_THREADS=4:
# the upstream binary initializes that path itself.
DESIGN = (
    (DEFAULT, 1, ("short", "long")),
    (TWO, 1, ("short", "long")),
    (TWO, 2, ("long", "short")),
    (DEFAULT, 2, ("long", "short")),
)


def child_environment(arm):
    if arm not in (DEFAULT, TWO):
        raise ValueError("unknown-thread-study-arm")
    env = studio.isolated_environment()
    # Same narrow inherited allowlist as the production launcher. Never read
    # or write a parent/host environment variable to select thread count.
    assert "RAYON_NUM_THREADS" not in env
    if arm == TWO:
        env["RAYON_NUM_THREADS"] = "2"
    return env


def child_command(port):
    return [
        str(studio.POCKET_EXE),
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--config",
        str(studio.POCKET_CONFIG),
        "--default-voice",
        str(studio.POCKET_VOICE),
        "--quantize",
    ]


@contextmanager
def native(arm, stop, closed):
    studio.validate_pocket(stop)
    port = studio.ports(1)[0]
    child = None
    try:
        child = studio.start_process(child_command(port), child_environment(arm))
        studio.wait_until(lambda: studio.pocket_health(port), [child], stop, 45, "local-speech-not-ready")
        yield port, child
    finally:
        studio.stop_process(child, timeout=12)
        closed.update(
            returncode=child.poll() if child is not None else None,
            port_closed=studio.socket_closed(port),
            child_exited=child is not None and child.poll() is not None,
        )
        if child is not None and not (closed["port_closed"] and closed["child_exited"]):
            raise studio.StudioError("owned-thread-study-speech-cleanup-unverified")


def filetime_ms(value):
    # FILETIME combines two unsigned 32-bit parts, 100ns increments.
    return ((int(value.dwHighDateTime) << 32) | int(value.dwLowDateTime)) / 10_000


class WindowsCpuClock:
    """Read only exact owned-process times plus aggregate system CPU times."""

    def __init__(self, handle):
        if os.name != "nt":
            raise OSError("windows-cpu-clock-unavailable")
        self.handle = wintypes.HANDLE(handle)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.process = kernel.GetProcessTimes
        self.process.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
        self.process.restype = wintypes.BOOL
        self.system = kernel.GetSystemTimes
        self.system.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3
        self.system.restype = wintypes.BOOL

    @classmethod
    def owned_child(cls, child):
        # Popen owns this process handle, so no PID lookup can sample a reused
        # PID or an unrelated process. Borrow it only inside the native context.
        return cls(int(child._handle))  # noqa: SLF001

    def snapshot(self):
        created, exited, kernel, user = [wintypes.FILETIME() for _ in range(4)]
        idle, system_kernel, system_user = [wintypes.FILETIME() for _ in range(3)]
        if not self.process(self.handle, *map(ctypes.byref, (created, exited, kernel, user))):
            raise OSError("owned-process-time-unavailable")
        if not self.system(*map(ctypes.byref, (idle, system_kernel, system_user))):
            raise OSError("system-time-unavailable")
        # Do not persist creation/exit timestamps or system uptime, names or
        # other process identifiers. Convert only timing durations.
        return {
            "process_cpu_ms": filetime_ms(kernel) + filetime_ms(user),
            "idle_ms": filetime_ms(idle),
            "kernel_ms": filetime_ms(system_kernel),
            "user_ms": filetime_ms(system_user),
        }


def cpu_intervals(samples):
    rows = []
    for a, b in zip(samples, samples[1:]):
        wall = b["at_ms"] - a["at_ms"]
        process = b["process_cpu_ms"] - a["process_cpu_ms"]
        idle = b["idle_ms"] - a["idle_ms"]
        kernel = b["kernel_ms"] - a["kernel_ms"]
        user = b["user_ms"] - a["user_ms"]
        # System kernel time includes idle. Counter reset/zero/invalid deltas
        # are unknown, never silently replaced by zero or clamped percentages.
        total = kernel + user
        if wall <= 0:
            continue
        rows.append(
            {
                "start_ms": a["at_ms"],
                "end_ms": b["at_ms"],
                "wall_ms": wall,
                "process_cpu_ms": process if process >= 0 else None,
                "process_core_equivalent": process / wall if process >= 0 else None,
                "host_busy_fraction": (total - idle) / total
                if idle >= 0 and kernel >= idle and user >= 0 and total > 0
                else None,
            }
        )
    return rows


def window_summary(intervals, start, end):
    """Time-weighted interval estimates for a bounded relative stall window."""
    valid = {"process_core_equivalent": [], "host_busy_fraction": []}
    for row in intervals:
        overlap = max(0, min(end, row["end_ms"]) - max(start, row["start_ms"]))
        if overlap:
            for key in valid:
                if row[key] is not None:
                    valid[key].append((row[key], overlap))
    result = {"start_ms": start, "end_ms": end, "duration_ms": end - start}
    for key, values in valid.items():
        coverage = sum(overlap for _, overlap in values)
        result[key] = sum(value * overlap for value, overlap in values) / coverage if coverage else None
        result[f"{key}_coverage_ms"] = coverage
        result[f"{key}_coverage_fraction"] = coverage / (end - start) if end > start else None
        result[f"{key}_interval_count"] = len(values)
    return result


def telemetry_summary(samples, native, errors):
    intervals = cpu_intervals(samples)
    gaps = [
        (left["ms"], right["ms"])
        for left, right in zip(native["frames"], native["frames"][1:])
        if right["ms"] - left["ms"] >= 250
    ]
    gaps.sort(key=lambda pair: pair[1] - pair[0], reverse=True)
    whole = window_summary(intervals, 0, native["elapsed_ms"])
    process_values = [row["process_cpu_ms"] for row in intervals if row["process_cpu_ms"] is not None]
    return {
        "available": bool(intervals)
        and all(
            (whole[f"{key}_coverage_fraction"] or 0) >= 0.8
            for key in ("process_core_equivalent", "host_busy_fraction")
        ),
        "snapshot_errors": errors,
        "sample_count": len(samples),
        "max_snapshot_interval_ms": max((row["wall_ms"] for row in intervals), default=None),
        "process_cpu_ms_measured": sum(process_values) if process_values else None,
        "request_window": whole,
        "first_pcm_window": window_summary(intervals, 0, native["first_pcm_ms"]),
        "largest_stall_windows": [window_summary(intervals, begin, end) for begin, end in gaps[:8]],
        "native_gaps_at_least_250ms": len(gaps),
        "intervals": intervals,
        "interpretation": "Aggregate OS counters; no core/thermal/process-name attribution. Relative stall alignment approximates request start.",
    }


class CpuCollector:
    def __init__(self, clock):
        self.clock = clock
        self.samples = []
        self.errors = 0
        self.finished = threading.Event()
        self.started = None

    def collect(self):
        at = (time.perf_counter() - self.started) * 1000
        try:
            self.samples.append({"at_ms": at, **self.clock.snapshot()})
        except OSError:
            self.errors += 1

    def loop(self):
        while not self.finished.wait(0.1):
            self.collect()

    @contextmanager
    def measure(self):
        self.started = time.perf_counter()
        self.collect()
        worker = threading.Thread(target=self.loop, name="vance-thread-study-counters", daemon=True)
        worker.start()
        try:
            yield
        finally:
            self.finished.set()
            worker.join(1)
            if worker.is_alive():
                raise AssertionError("counter collection did not close")
            self.collect()


def measured(speech, text, stop, clock, retained=None):
    collector = CpuCollector(clock)
    with collector.measure():
        native = pocket.direct(speech, text, stop, retained)
    return native, telemetry_summary(collector.samples, native, collector.errors)


def assess(rows):
    """Require paired repeatable long improvement; no automatic promotion."""
    pairs = []
    for pair in (1, 2):
        for literal in ("short", "long"):
            base = next(
                item["native"]
                for item in rows
                if (item["arm"], item["pair"], item["literal"]) == (DEFAULT, pair, literal)
            )
            candidate = next(
                item["native"]
                for item in rows
                if (item["arm"], item["pair"], item["literal"]) == (TWO, pair, literal)
            )
            ratio = candidate["elapsed_ms"] / base["elapsed_ms"]
            onset_delta = candidate["first_pcm_ms"] - base["first_pcm_ms"]
            gap_delta = (candidate["frame_gap_ms"]["max"] or 0) - (base["frame_gap_ms"]["max"] or 0)
            candidate_rate = candidate["sustained_audio_to_wall_ratio"]
            reasons = []
            if literal == "long":
                if ratio > 0.8:
                    reasons.append("long-wall-improvement-below-20pct")
                if candidate_rate is None or candidate_rate < 1:
                    reasons.append("candidate-below-realtime")
            elif ratio > 1.15:
                reasons.append("short-wall-regression")
            if onset_delta > 100:
                reasons.append("first-pcm-regression")
            if gap_delta > 100:
                reasons.append("max-gap-regression")
            pairs.append(
                {
                    "pair": pair,
                    "literal": literal,
                    "wall_ratio": ratio,
                    "first_pcm_delta_ms": onset_delta,
                    "max_frame_gap_delta_ms": gap_delta,
                    "candidate_sustained_ratio": candidate_rate,
                    "regressions": reasons,
                }
            )
    return {
        "advance_to_browser_trial": all(not row["regressions"] for row in pairs),
        "promote": False,
        "pairs": pairs,
        "interpretation": "Direct timing screen only; no listening or browser quality claim.",
    }


def run(output, stop):
    report = {
        "complete": False,
        "spend": 0,
        "external_provider_calls": 0,
        "physical_listener": False,
        "voice": "pocket-alba",
        "mode": "int8",
        "design": [{"arm": arm, "pair": pair, "order": order} for arm, pair, order in DESIGN],
        "logical_cpus": os.cpu_count(),
        "source_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "expected_pocket_binary_sha256": studio.POCKET_HASHES[studio.POCKET_EXE],
        "rayon_marker_count": studio.POCKET_EXE.read_bytes().count(b"RAYON_NUM_THREADS"),
        "literal_text": pocket.LITERALS,
        "sidecars": [],
        "rows": [],
        "evidence": "actual pinned local int8 Pocket PCM and read-only Windows CPU counters; no browser, microphone, raw audio or listener",
    }

    def save(**updates):
        report.update(updates)
        (output / "partial-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE)
    assert "pocket-alba" in assets
    assert report["rayon_marker_count"] > 0, "pinned binary does not contain expected control marker"
    save()
    with patch("requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")) as outbound:
        for arm, pair, order in DESIGN:
            if stop.is_set():
                raise studio.StudioStopped
            evidence = {
                "arm": arm,
                "pair": pair,
                "rayon_num_threads": "2" if arm == TWO else None,
                "quantized": True,
            }
            report["sidecars"].append(evidence)
            save()
            try:
                with StockVoiceBank(assets) as bank, native(arm, stop, evidence) as (port, child):
                    clock = WindowsCpuClock.owned_child(child)
                    speech = pocket.TimedPocket(port, bank)
                    speech.select_stock_voice("pocket-alba")
                    warmup, warm_cpu = measured(speech, "Ready.", stop, clock)
                    evidence["excluded_warmup"] = {"native": warmup, "telemetry": warm_cpu}
                    save()
                    for literal in order:
                        if stop.is_set():
                            raise studio.StudioStopped
                        native_result, telemetry = measured(speech, pocket.LITERALS[literal], stop, clock)
                        row = {
                            "arm": arm,
                            "pair": pair,
                            "literal": literal,
                            "complete": True,
                            "native": native_result,
                            "telemetry": telemetry,
                        }
                        report["rows"].append(row)
                        save()
                        print(
                            json.dumps(
                                {
                                    "arm": arm,
                                    "pair": pair,
                                    "literal": literal,
                                    "first_pcm_ms": native_result["first_pcm_ms"],
                                    "elapsed_ms": native_result["elapsed_ms"],
                                    "sustained_ratio": native_result["sustained_audio_to_wall_ratio"],
                                    "max_frame_gap_ms": native_result["frame_gap_ms"]["max"],
                                    "process_cpu_ms": telemetry["process_cpu_ms_measured"],
                                    "process_core_equivalent": telemetry["request_window"][
                                        "process_core_equivalent"
                                    ],
                                    "host_busy_fraction": telemetry["request_window"]["host_busy_fraction"],
                                }
                            ),
                            flush=True,
                        )
                    evidence["asset_requests"] = bank.served_counts()
                save()
            except BaseException as exc:
                save(failed_arm=arm, failed_pair=pair, failure_type=type(exc).__name__)
                raise
        assert outbound.call_count == 0
    save(complete=True, assessment=assess(report["rows"]))
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = studio.private_file(args.out)
    output.mkdir()
    with ExitStack() as guards:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        lifetime = WindowsLifetime()
        guards.callback(lifetime.close)
        with stop_event() as stop:
            run(output, stop)


if __name__ == "__main__":
    main()

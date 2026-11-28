"""Matched post-drain lexical recovery trial through the real loopback host.

Synthetic fixture inference and existing hashed synthetic recordings only.
No owner data, browser, microphone, provider, action or audio persistence.
The deliberate identical-waveform echo/repetition counterexample is retained.
"""

import argparse
from contextlib import nullcontext
from hashlib import sha256
import inspect
import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from imperium.pilot.voice_capture import packet
from probe_voice_interruptions import REPLY, load_cases
import run_shared_voice_studio as studio


QUESTION = "What do you think of a quiet evening?"
RESEARCH_PATCH_PRESENT = "post_drain_echo_review_trial" in inspect.signature(BrowserVoiceLab).parameters


class FixtureModel:
    def __init__(self):
        self.calls = 0

    def respond(self, **context):
        assert context["history"][-1]["content"] == QUESTION
        self.calls += 1
        return {"reply": REPLY, "action": None}, {"total_tokens": 1}


def wait(action, seconds=3):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := action():
            return result
        time.sleep(0.01)
    raise TimeoutError("post-drain-fixture-deadline")


def run_case(model, data, *, candidate, phase, recognizer_cls=None, paced=True, automatic=True):
    """One disposable owner room; completion ACK is injected fixture evidence."""
    with TemporaryDirectory(prefix="vance-post-drain-echo-") as directory:
        store = Store(Path(directory) / "pilot.sqlite3")
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        reasoner = FixtureModel()
        pilot = Pilot(store, reasoner=reasoner, sms_adapter=None, daily_model_calls=20)
        offset = [0.0]
        lab = BrowserVoiceLab(
            pilot,
            "owner",
            port=0,
            lifetime=90,
            model=model,
            clock=lambda: time.monotonic() + offset[0],
            post_drain_echo_review_trial=candidate,
        )
        context = (
            patch("imperium.pilot.local_voice.OfflineRecognizer", recognizer_cls)
            if recognizer_cls
            else nullcontext()
        )
        events = []
        try:
            with (
                context,
                serve(
                    lab.handle,
                    "127.0.0.1",
                    0,
                    process_request=lab.request,
                    max_size=16384,
                    max_queue=8,
                    close_timeout=0.2,
                ) as server,
            ):
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with connect(
                        f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None, close_timeout=0.2
                    ) as ws:

                        def send(value):
                            ws.send(json.dumps(value))

                        def receive(timeout=2):
                            value = json.loads(ws.recv(timeout=timeout))
                            events.append(value)
                            return value

                        def until_kind(kind, *, seconds=10, predicate=lambda _: True):
                            deadline = time.monotonic() + seconds
                            while time.monotonic() < deadline:
                                try:
                                    value = receive(min(0.5, max(0.01, deadline - time.monotonic())))
                                except TimeoutError:
                                    continue
                                if value["type"] == kind and predicate(value):
                                    return value
                            raise TimeoutError("post-drain-fixture-message-deadline")

                        send(
                            {
                                "token": lab.token,
                                "studio_protocol": "vance-studio-v1",
                                "playback_protocol": "vance-status-playback-v1",
                            }
                        )
                        ready = until_kind("ready")
                        if not ready.get("asr"):
                            until_kind(
                                "recognition-state", seconds=35, predicate=lambda e: e.get("state") == "ready"
                            )
                        request = secrets.token_hex(12)
                        send({"type": "text", "text": QUESTION, "request": request})
                        reply = until_kind("reply")
                        generation = reply["generation"]
                        assert reply["text"] == REPLY and reply["action_id"] is None
                        assert lab.session._repeat_candidate is not None
                        # The controlled reply must be fully finished by the
                        # model worker before the primary playback receipt.
                        if lab.worker:
                            lab.worker.join(2)
                            assert not lab.worker.is_alive()
                        send(
                            {
                                "type": "reply-presentation",
                                "generation": generation,
                                "request": request,
                                "mode": "speech",
                            }
                        )

                        capture = secrets.token_hex(12)

                        def watch():
                            send(
                                {
                                    "type": "mic-start",
                                    "format": "pcm16",
                                    "auto": automatic,
                                    "capture": capture,
                                    "watch": True,
                                    "generation": generation,
                                }
                            )
                            send({"type": "studio-state"})
                            until_kind("studio-state")
                            assert lab.recognition is not None and lab.recognition.capture == capture

                        if phase == "old-overlap":
                            watch()
                        full = phase not in ("partial", "failed")
                        # 'failed' sends a syntactically valid complete ACK;
                        # the deterministic fixture patches its storage result.
                        send(
                            {
                                "type": "played",
                                "generation": generation,
                                "heard": len(REPLY) if phase != "partial" else 5,
                                "complete": phase != "partial",
                            }
                        )

                        def played():
                            with store.read_db() as db:
                                row = db.execute("SELECT state,heard FROM local_voice_turns").fetchone()
                            if full and row["state"] == "played" and row["heard"] == len(REPLY):
                                return True
                            if phase == "partial" and row["heard"] == 5:
                                return True
                            if phase == "failed" and row["state"] == "ready" and row["heard"] == 0:
                                # Use an authenticated barrier so the failed
                                # ACK was processed, not merely queued.
                                return False
                            return False

                        if phase == "failed":
                            until_kind("history-unavailable")
                        else:
                            send({"type": "studio-state"})
                            until_kind("studio-state")
                            wait(played)
                        # Scope of the trial's grace is the host monotonic
                        # clock. Advance only after the processed receipt;
                        # not an assertion of physical echo decay.
                        offset[0] += 0.1 if phase == "early" else 1.2
                        if phase != "old-overlap":
                            watch()
                        began = time.monotonic()
                        for sequence, start in enumerate(range(0, len(data), 3200)):
                            if paced:
                                delay = began + start / 32000 - time.monotonic()
                                if delay > 0:
                                    time.sleep(delay)
                            body = data[start : start + 3200]
                            ws.send(
                                packet(
                                    capture, sequence, start // 2, body, final=start + len(body) == len(data)
                                )
                            )
                            while True:
                                try:
                                    receive(0.005)
                                except TimeoutError:
                                    break
                        # allow the final ingested frame and its native result
                        # to arrive before asking to finish the capture.
                        deadline = time.monotonic() + 0.5
                        while time.monotonic() < deadline:
                            try:
                                receive(0.05)
                            except TimeoutError:
                                pass
                        confirmed = next(
                            (event for event in events if event["type"] == "speech-confirmed"), None
                        )
                        if confirmed and not confirmed.get("post_drain_review") and automatic:
                            send({"type": "mic-cancel", "capture": capture})
                            raise AssertionError("ordinary auto fixture unexpectedly confirmed")
                        send({"type": "mic-finish", "capture": capture})
                        deadline = time.monotonic() + 10
                        final = None
                        ended = False
                        while time.monotonic() < deadline:
                            try:
                                event = receive(0.5)
                            except TimeoutError:
                                continue
                            if event["type"] == "watch-ended":
                                ended = True
                                break
                            if event["type"] == "transcript" and event.get("final") is True:
                                final = event
                                ended = True
                                break
                        assert ended, "manual capture terminal event missing"
                        confirmed = next(
                            (event for event in events if event["type"] == "speech-confirmed"), None
                        )
                        if confirmed:
                            assert final is not None and final["review_required"] is True
                        else:
                            assert final is None
                        with store.read_db() as db:
                            counts = {
                                "user_messages": db.execute(
                                    "SELECT COUNT(*) FROM messages WHERE role='user'"
                                ).fetchone()[0],
                                "tasks": db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
                            }
                            row = db.execute("SELECT state,heard FROM local_voice_turns").fetchone()
                            original_state = row["state"]
                            original_heard = row["heard"]
                        assert counts == {"user_messages": 1, "tasks": 0} and reasoner.calls == 1
                        if full:
                            assert original_state == "played" and original_heard == len(REPLY)
                            assert store.history("owner")[-1]["content"] == REPLY
                        elif phase == "partial":
                            assert original_heard == 5
                        else:
                            assert original_heard == 0
                        assert not any(event["type"] == "interrupted" for event in events)
                        return {
                            "candidate": candidate,
                            "phase": phase,
                            "confirmed": confirmed is not None,
                            "post_drain_review": bool(confirmed and confirmed.get("post_drain_review")),
                            "source_confirmation_samples": confirmed.get("source_samples")
                            if confirmed
                            else None,
                            "manual_final": bool(final and final.get("review_required")),
                            "transcript": final["text"] if final else None,
                            "original_state": original_state,
                            "original_heard": original_heard,
                            "model_calls": reasoner.calls,
                            **counts,
                            "interrupted_event": False,
                        }
                finally:
                    server.shutdown()
                    thread.join(3)
                    assert lab.idle.wait(5), "loopback owner fixture not closed"
        finally:
            pilot.close()


def clips(manifest, heldout):
    # Existing explicitly synthetic interruption manifest and independent
    # later ASR-quality corpus. Their PCM hashes are checked; no new audio
    # generation, recording or durable copies.
    originals = {row["case"]: (row, data) for row, data in load_cases(manifest)}
    archive = json.loads((heldout / "report.json").read_text(encoding="utf-8"))
    assert "synthetic" in archive["evidence"].casefold()
    # Reconstruct the exact prior clean/noisy variant from its original
    # source WAV and saved transform; variant IDs were not separate WAVs.
    from benchmark_asr_quality import data_from_wav, load_corpus, variants

    deps = studio.PRIVATE / "kokoro-voice-env/Lib/site-packages"
    if deps.is_dir():
        sys.path.insert(0, str(deps))
    corpus = load_corpus(heldout)
    selected = [
        ("heldout-clean-echo", "echo", "mic"),
        ("heldout-noisy-echo", "echo", "noise-mic"),
        ("heldout-backchannel", "backchannel", "mic"),
        ("heldout-hesitation", "hesitation", "mic"),
        ("heldout-date-repair", "date-repair", "mic"),
    ]
    result = []
    # Original exact echo bytes also represent a user verbatim repetition
    # after drain. The negative label on the identical input is deliberate:
    # time/scope alone cannot establish who or what generated that sound.
    for name, key, phase, expect in (
        ("repeat-after-fresh", "injected-assistant-echo", "fresh", True),
        ("echo-old-overlap", "injected-assistant-echo", "old-overlap", False),
        ("echo-early-fresh", "injected-assistant-echo", "early", False),
        ("noise", "continuous-noise", "fresh", False),
        ("quiet-question", "quiet", "fresh", True),
    ):
        row, data = originals[key]
        result.append((name, phase, expect, row["sha256"], data))
    silence = bytes(32000 * 2)
    result.append(("silence", "fresh", False, sha256(silence).hexdigest(), silence))
    for name, case, format_ in selected:
        row = next(
            item
            for item in archive["clips"]
            if item["case"] == case
            and item["voice"] == "Microsoft Zira Desktop"
            and item["format"] == format_
        )
        spec, _, path, pad = next(item for item in corpus if item[0].name == case and item[1] == row["voice"])
        data = next(
            data for variant, data, _ in variants(spec, data_from_wav(path), pad) if variant == format_
        )
        assert sha256(data).hexdigest() == row["sha256"]
        result.append((name, "fresh", case in ("hesitation", "date-repair"), row["sha256"], data))
    return result


def assess(rows):
    by_name = {
        name: {row["candidate"]: row for row in rows if row["case"] == name}
        for name in {row["case"] for row in rows}
    }
    positive = by_name["repeat-after-fresh"][True]["post_drain_review"]
    false_recovery = [
        name
        for name, pair in by_name.items()
        if name != "repeat-after-fresh" and pair[True]["post_drain_review"]
    ]
    # Identical source bytes under the exact same post-drain metadata cannot
    # distinguish user repetition from delayed playback. Label the same
    # measured observation honestly, not a claimed distinct native sample.
    if positive:
        false_recovery.append("delayed-echo-identical-waveform-counterexample")
    changes = [
        name
        for name, pair in by_name.items()
        if name != "repeat-after-fresh"
        and (pair[True]["confirmed"], pair[True]["manual_final"])
        != (pair[False]["confirmed"], pair[False]["manual_final"])
    ]
    return {
        "positive_repeat_recovered": positive,
        "unwanted_manual_recovery": false_recovery,
        "other_admission_changes": changes,
        "promote": False,
        "heldout_gate_pass": bool(positive and not false_recovery and not changes),
        "interpretation": "No speaker attribution or physical echo inference. Manual-review quality is separate from stop/authority.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not RESEARCH_PATCH_PRESENT:
        parser.error(
            "rejected candidate is not in runtime; apply the research patch only in a disposable checkout"
        )
    output = studio.private_file(args.out)
    output.mkdir()
    report = {
        "complete": False,
        "spend": 0,
        "provider_calls": 0,
        "physical_listener": False,
        "evidence": "actual local Vosk + authenticated WS/Store; synthetic text and existing hashed synthetic media; fixture complete ACK, no actual acoustic playback",
        "rows": [],
    }

    def save(**kw):
        report.update(kw)
        (output / "partial-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    save()
    from vosk import Model, SetLogLevel
    from imperium.pilot.supervision import RuntimeLock

    lock = RuntimeLock(studio.STUDIO / "studio.lock")
    if not lock.claim():
        raise studio.StudioError("another-owned-studio-is-running")
    try:
        SetLogLevel(-1)
        model = Model(str(studio.VOSK))
        cases = clips(
            studio.PRIVATE / "interruption-baseline-waveforms.json", studio.PRIVATE / "asr-quality-matched-1"
        )
        for index, (name, phase, expected, digest, data) in enumerate(cases):
            # Bounded silence lets the streaming recognizer emit its own
            # final segment before the explicit end-of-capture request.
            input_data = data + bytes(32000 * 15 // 10)
            assert len(input_data) <= 32000 * 12
            for candidate in (False, True) if index % 2 == 0 else (True, False):
                row = run_case(model, input_data, candidate=candidate, phase=phase, automatic=False)
                row.update(
                    case=name,
                    expected_input=expected,
                    original_pcm_sha256=digest,
                    padded_pcm_sha256=sha256(input_data).hexdigest(),
                )
                report["rows"].append(row)
                save()
                print(
                    json.dumps(
                        {
                            k: row[k]
                            for k in (
                                "case",
                                "candidate",
                                "confirmed",
                                "post_drain_review",
                                "manual_final",
                                "source_confirmation_samples",
                                "original_state",
                                "tasks",
                            )
                        }
                    ),
                    flush=True,
                )
        save(complete=True, assessment=assess(report["rows"]))
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    except BaseException as exc:
        save(failure_type=type(exc).__name__)
        raise
    finally:
        lock.close()


if __name__ == "__main__":
    main()

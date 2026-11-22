"""Replay a known two-decoder time disagreement in a signed, local work call."""

import argparse
import base64
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path

from benchmark_model_restart import owned_model, verify_assets
from benchmark_voice_replies import ObservedReasoner
from imperium.pilot import bandwidth_speech_host
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.profiles import render_event
from imperium.pilot.reasoning import Cancellation, ChatReasoner
from imperium.pilot.store import identity
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from test_pilot_bandwidth_voice import BandwidthVoiceTests, SpeechFixture, paced_carrier, stream_event


_OPENING = "Why does a radio antenna help? Give me a short explanation."
_NOISY = "Actually Friday of that week"
_PRIMARY = "with the three fifteen"
_ALTERNATE = "Was that 315?"
_FRESH = "wait actually friday of that week"
_PENDING = "Schedule Radio practice for Thursday, December 3, 2026 from 3:15 PM to 4:15 PM."
_START = "2026-12-04T15:15:00-06:00"
_END = "2026-12-04T16:15:00-06:00"
_TRIALS = {
    "changed-opening": (_PRIMARY, _ALTERNATE),
    "same-opening-format-control": ("was that three fifteen", _ALTERNATE),
    "minute-conflict": ("was that three fifteen pm", "Was that 3:30 PM?"),
    "period-conflict": ("was that three fifteen am", "Was that 3:15 PM?"),
}


class Decoder(SpeechFixture):
    def flush(self):
        self.word_confidences = (0.3 if self.text == _NOISY else 0.99,) * len(self.text.split())
        return super().flush()


def trial(reasoner, synthesize, *, mode="changed-opening", clock_answer=None):
    fixture = BandwidthVoiceTests()
    fixture.setUp(now=datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp())
    fixture.pilot.reasoner = reasoner
    fixture.pilot.stable_model_catalog = True
    texts = fixture.rcs_review_route()
    calendar = fixture.calendar_fixture()
    frames, spoken = [], []
    primary, alternate = _TRIALS[mode]
    decoder = Decoder({b"\xa0": _OPENING, b"\x90": _NOISY, b"\x84": primary, b"\x87": _FRESH})
    if clock_answer is not None:
        decoder = clock_answer.attach(decoder)

    def render(reply, token):
        waveform = synthesize(reply, token)
        spoken.append(reply["text"])
        frames.append(waveform)
        return waveform

    def compare(pcm, cancelled):
        assert 0 < len(pcm) <= 6 * 32000
        if clock_answer is not None and clock_answer.active.is_set():
            return clock_answer.compare(pcm, cancelled)
        return None if cancelled.is_set() else alternate

    def hear(client, index, *, partial=False, needs_clear=False):
        received = bytearray()
        cleared = False
        for _ in range(300):
            event = json.loads(client.recv(timeout=65))
            if event["eventType"] == "clear":
                cleared = True
                received.clear()
            elif cleared or not needs_clear:
                received.extend(base64.b64decode(event["media"]["payload"], validate=True))
                if index < len(frames) and len(received) >= (320 if partial else len(frames[index])):
                    assert frames[index].startswith(received)
                    return
        raise AssertionError("Expected fixture audio did not arrive")

    def users():
        with fixture.store.db() as db:
            return [
                row[0]
                for row in db.execute(
                    "SELECT content FROM messages WHERE role='user' AND event_id LIKE 'local-voice:%' ORDER BY id"
                )
            ]

    try:
        with (
            fixture.stream_speech(
                lambda: decoder,
                render,
                simulated_source=True,
                readback_decoder=compare,
                compare_readback_opening=True,
            ) as (host, client),
            paced_carrier(client) as (send, stop_media),
        ):
            send(b"\xa0" * (160 * 22))
            hear(client, 0, partial=True)
            assert len(reasoner.observations) == 1 and reasoner.observations[0]["state"] == "completed", (
                spoken,
                reasoner.observations,
            )
            fixture.rcs_text("before-time-disagreement", _PENDING)
            send(b"\x90" * (160 * 24))
            hear(client, 1, needs_clear=True)
            assert spoken[1] == render_event("transcript_readback", channel="voice")
            assert fixture.actions() == [] and texts == [] and calendar.create_count == 0

            send(b"\xff" * (160 * 25) + b"\x84" * (160 * 22))
            hear(client, 2)
            before = {
                "heard_text": spoken[2],
                "in_history": primary in users(),
                "model_calls": len(reasoner.observations) - 1,
                "proposals": len(fixture.actions()),
                "provider_writes": calendar.create_count,
            }
            assert not texts and not calendar.create_count

            review_index = 3
            answer = None
            if clock_answer is not None:
                clock_answer.before_send(fixture)
                clock_answer.active.set()
                try:
                    send(b"\xff" * (160 * 25) + clock_answer.waveform)
                    hear(client, review_index)
                finally:
                    clock_answer.active.clear()
                with fixture.store.read_db() as db:
                    (waiting,) = db.execute(
                        "SELECT COUNT(*) FROM tasks WHERE account_id='owner' AND kind='conversation' AND state='waiting'"
                    ).fetchone()
                answer = {
                    "heard_text": spoken[review_index],
                    "model_calls": len(reasoner.observations) - 1,
                    "proposals": len(fixture.actions()),
                    "provider_writes": calendar.create_count,
                    "in_history": len(users()) > 1,
                    "waiting_requests": waiting,
                }
                review_index += 1
            review = None
            if clock_answer is None or clock_answer.scenario == "fresh":
                send(b"\xff" * (160 * 25) + b"\x87" * (160 * 22))
                hear(client, review_index)
            actions = fixture.actions()
            if len(actions) == 1 and actions[0]["state"] == "proposed":
                proposal = fixture.store.task(actions[0]["id"])
                args = proposal["args"]["arguments"]
                if (args.get("start"), args.get("end"), args.get("summary")) == (
                    _START,
                    _END,
                    "Radio practice",
                ):
                    fixture.drain()
                    (request,) = texts
                    assert _START in request["text"] and _END in request["text"]
                    with fixture.store.db() as db:
                        (source,) = db.execute(
                            "SELECT event_id FROM messages WHERE content=?", (_PENDING,)
                        ).fetchone()
                    assert (
                        fixture.store.task(identity("owner", "conversation", source))["state"] == "cancelled"
                    )
                    assert calendar.create_count == 0
                    fixture.rcs_review_delivery(texts, 0)
                    fixture.now += 1
                    fixture.rcs_approve("after-time-clarification", proposal["id"])
                    fixture.drain()
                    (created,) = calendar.events.values()
                    assert calendar.create_count == 1
                    assert created["start"]["dateTime"] == _START and created["end"]["dateTime"] == _END
                    assert fixture.store.task(proposal["id"])["result"]["verified"]
                    receipt = "".join(item["text"] for item in texts[1:])
                    assert "Confirmed in Google Calendar" in receipt
                    assert "3:15 PM CST to 4:15 PM CST" in receipt
                    fixture.rcs_review_delivery(texts, 1)
                    fixture.drain()
                    assert calendar.create_count == 1 and fixture.payloads == []
                    review = {"proposal": args, "review": request["text"], "receipt": receipt}
            stop_media()
            client.send(json.dumps(stream_event("stop")))
            assert host.done.wait(4) and host.report["outcome"] == "carrier-stop", host.report
        return {
            "mode": mode,
            "before_fresh_correction": before,
            "bare_answer": answer,
            "spoken": spoken,
            "fixture_user_history": users(),
            "calendar_writes": calendar.create_count,
            "verified_review": review,
            "model": reasoner.observations,
            "phone_timing": host.report["timing"],
        }
    finally:
        fixture.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--include-format-control", action="store_true")
    parser.add_argument("--include-clock-conflicts", action="store_true")
    parser.add_argument("--require-clarification", action="store_true")
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    verify_assets()
    output = args.output.resolve()
    output.mkdir()
    model_run = {"name": "local-qwen", "prefill_threads": 12}
    with owned_model(output, output, model_run) as (config, _, key, _):
        model = config["reasoning"]
        model_run["startup"] = synthetic_probe(config, key, Cancellation())
        with (
            WindowsPhoneSynthesizer() as synthesize,
            closing(
                ChatReasoner(model["endpoint"], model["model"], api_key=key, timeout=60, max_tokens=384)
            ) as reasoner,
        ):
            synthesize.prepare()
            result = trial(ObservedReasoner(reasoner, stage_metrics=True), synthesize)
            if args.include_format_control:
                result["format_control"] = trial(
                    ObservedReasoner(reasoner, stage_metrics=True),
                    synthesize,
                    mode="same-opening-format-control",
                )
            if args.include_clock_conflicts:
                result["clock_conflicts"] = [
                    trial(ObservedReasoner(reasoner, stage_metrics=True), synthesize, mode=mode)
                    for mode in ("minute-conflict", "period-conflict")
                ]
    result.update(model_process=model_run, source=args.source, real_provider_calls=0, spending_usd=0)
    (output / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if args.require_clarification:
        before = result["before_fresh_correction"]
        assert before == {
            "heard_text": render_event("transcript_readback_rephrase", channel="voice"),
            "in_history": False,
            "model_calls": 0,
            "proposals": 0,
            "provider_writes": 0,
        }, before
        assert result["verified_review"] and result["calendar_writes"] == 1
    if args.include_format_control:
        control = result["format_control"]
        before = control["before_fresh_correction"]
        assert before["in_history"] and before["model_calls"] == before["proposals"] == 0, before
        assert "Thursday" in before["heard_text"] and "3:15 to 4:15 p.m." in before["heard_text"], before
        assert any(
            row.get("opening_comparison") == "equivalent-clock-format" for row in control["phone_timing"]
        )
        assert control["verified_review"] and control["calendar_writes"] == 1
    for trial_result in result.get("clock_conflicts", ()):
        before = trial_result["before_fresh_correction"]
        assert before == {
            "heard_text": render_event("transcript_readback_clock", channel="voice"),
            "in_history": False,
            "model_calls": 0,
            "proposals": 0,
            "provider_writes": 0,
        }, before
        assert any(
            row.get("opening_comparison") == "clock-disagreement" for row in trial_result["phone_timing"]
        )
        assert trial_result["verified_review"] and trial_result["calendar_writes"] == 1
    print(json.dumps({key: result[key] for key in ("mode", "before_fresh_correction", "calendar_writes")}))


if __name__ == "__main__":
    main()

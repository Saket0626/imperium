"""Measure synthesis padding on identical signed local phone turns."""

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from typing import Any

from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_phone_endpoints import Case, trial
from probe_voice_interruptions import stats


_VOICES = ("Microsoft David Desktop", "Microsoft Zira Desktop")
_QUESTION = "What time is it?"
_EXPECTED = "what time is it"
_DIGITAL_ZERO = b"\xff\x7f"
_ARMS = (None, 20, 40, 60)


def trial_with_padding(model, synthesize, case, reply_voice, leading_ms):
    renders = []

    def capture(reply, cancellation):
        original = synthesize(reply, cancellation)
        silence = len(original) - len(original.lstrip(_DIGITAL_ZERO))
        removed = 0
        if leading_ms is not None and silence < len(original):
            removed = max(0, silence - leading_ms * 8)
        sent = original[removed:]
        renders.append((original, sent, removed))
        return sent

    row = trial(model, capture, case, 720, use_saved_patience=True, reply_voice=reply_voice)
    assert row["complete_in_one_turn"] and not row["clear_submissions"] and not row["readbacks"], row
    ((original, sent, removed),) = renders
    assert row["reply_sha256"] == sha256(sent).hexdigest(), row
    return row | {
        "control_sha256": sha256(original).hexdigest(),
        "removed_ms": removed / 8,
        "leading_ms": leading_ms,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    results: dict[int | None, list[dict[str, Any]]] = {arm: [] for arm in _ARMS}
    with (
        args.output.open("x", encoding="utf-8") as report,
        WindowsPhoneSynthesizer() as caller,
        WindowsPhoneSynthesizer(trim_trailing_padding=True) as synthesize,
    ):
        inputs = {
            voice: caller({"text": _QUESTION, "voice": {"voice_id": "sapi:" + voice}}, Cancellation())
            for voice in _VOICES
        }
        synthesize.prepare()
        for pair, (input_voice, reply_voice) in enumerate(product(_VOICES, _VOICES)):
            case = Case("clock", inputs[input_voice], _EXPECTED)
            rows = []
            for leading_ms in _ARMS[pair:] + _ARMS[:pair]:
                row = trial_with_padding(model, synthesize, case, reply_voice, leading_ms)
                opening = row["received_clock_opening"]
                assert opening is not None, row
                if leading_ms is None:
                    assert opening["verified"], row
                results[leading_ms].append(opening)
                record = row | {"pair": pair, "input_voice": input_voice, "reply_voice": reply_voice}
                report.write(json.dumps(record) + "\n")
                report.flush()
                rows.append(row)
            assert len({row["input_sha256"] for row in rows}) == 1
            assert len({row["control_sha256"] for row in rows}) == 1
    for arm, readings in results.items():
        verified = [reading for reading in readings if reading["verified"]]
        timings = (
            {
                key: stats([reading[key] for reading in verified])
                for key in ("first_packet_ms", "opening_start_packet_ms", "first_word_packet_ms")
            }
            if verified
            else {}
        )
        print(json.dumps({"leading_ms": arm, "verified": len(verified), "total": len(readings), **timings}))


if __name__ == "__main__":
    main()

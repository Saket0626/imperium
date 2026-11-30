"""Rehearse the existing authored synthetic listening pair over local multipart only.

Requires the already generated disposable phone-listening-source bundle.
Reads no owner recordings, credentials or condition labels into any request;
reports only safe aggregate evidence counts and no answer distributions.
"""

from hashlib import sha256
import json
from pathlib import Path

from imperium.pilot import audio_decisions as decision, audio_decisions_multipart as wire, voice_evaluation
from test_pilot_audio_decisions_multipart import admitted, server

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / ".vance/phone-listening-source"
EXPECTED_PROVENANCE = (
    "synthetic input and analysis cues; complete loopback WebSocket audio from Vosk and Windows SAPI"
)


def run():
    # Fixed already authored fixture bundle only; never a user-selected path.
    if BUNDLE.resolve() != BUNDLE or BUNDLE.is_symlink():
        raise ValueError("synthetic-listening-bundle-unavailable")
    key = voice_evaluation.verify(BUNDLE)
    if (
        key.get("evidence") != EXPECTED_PROVENANCE
        or any(key.get(k) != 0 for k in ("external_writes", "new_model_calls", "live_provider_calls"))
        or len(key["clips"]) != 12
        or key["sample_rate"] != wire.SAMPLE_RATE
        or key["clips"][0]["pair"] != key["clips"][1]["pair"]
    ):
        raise ValueError("synthetic-listening-bundle-unavailable")
    count = 0
    samples = 0
    for row in key["clips"][:2]:
        if (
            row.get("clip_format") == "wire-timeline"
            or row["input_samples"] <= 0
            or row["reply_samples"] <= 0
            or row["authored_gap_ms"] not in {600, 800}
        ):
            raise ValueError("synthetic-listening-clip-unavailable")
        path = BUNDLE / "media" / (row["id"] + ".wav")
        if path.is_symlink() or path.resolve() != path:
            raise ValueError("synthetic-listening-clip-unavailable")
        wav = path.read_bytes()
        if sha256(wav).hexdigest() != row["sha256"]:
            raise ValueError("synthetic-listening-clip-unavailable")
        selected = decision.FixtureClip(
            key["bundle_id"],
            row["id"],
            row["sha256"],
            (row["samples"] * 1000 + wire.SAMPLE_RATE - 1) // wire.SAMPLE_RATE,
            True,
        )
        if wire.validated_samples(selected, wav) != row["samples"]:
            raise ValueError("synthetic-listening-clip-unavailable")
        with server(wav) as (port, counts):
            adapter = wire.HumeDecisionMultipartFixtureAdapter(
                wire.FixtureLoopbackTransport(port), clock=lambda: 10.0
            )
            permit = decision.FixturePermit(selected, enabled=True, expires_at=20)
            result = adapter.evaluate(selected, permit, wav=wav, admission=admitted(selected))
            if (
                result.clip != selected
                or result.rubric_sha256 != decision.RUBRIC_SHA256
                or counts
                != {
                    "post": 1,
                    "verified": 1,
                    "other": 0,
                    "errors": 0,
                }
            ):
                raise ValueError("synthetic-listening-probe-failed")
            count += counts["verified"]
            samples += row["samples"]
        # Explicitly discard in-memory per-clip distribution/bytes before next.
        del wav, result, selected, permit
    return {
        "complete": True,
        "evidence": "verified existing authored synthetic caller-first listening pair; actual local HTTP multipart and canned answers",
        "fixture_clips": count,
        "verified_exact_multipart_requests": count,
        "verified_sample_frames_total": samples,
        "sample_rate": wire.SAMPLE_RATE,
        "fixture_blind_pair": True,
        "fixed_rubric_sha256": decision.RUBRIC_SHA256,
        "real_provider_calls": 0,
        "human_ratings": 0,
        "per_clip_scores_persisted": False,
        "new_audio_artifacts": 0,
        "spend": 0,
    }


if __name__ == "__main__":
    try:
        print(json.dumps(run(), indent=2))
    except (OSError, ValueError, KeyError, TypeError, AssertionError):
        raise SystemExit("Synthetic listening verification unavailable; no live fallback.") from None

"""Replay exact prior native output through the integrated owner-voice journal.

Synthetic fixture replay only; never starts a model or uses external providers.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import secrets
import statistics
import time

from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_draft_time_revision import DraftJournalTests

NATIVE_REPORT_SHA256 = "4789f134ea22b4351e0ed4cabb11d2bc9b170fa9ba4dfca79db9075269e8fbf6"


def replay(source):
    data = source.read_bytes()
    if sha256(data).hexdigest() != NATIVE_REPORT_SHA256:
        raise ValueError("unrecognized native benchmark report")
    report = json.loads(data)
    assert report["complete"] and report["child_reaped"] and report["port_closed"]
    prior, correction = [
        row for row in report["rows"] if row["phase"] == "draft-correction" and row["mode"] == "baseline"
    ]
    assert prior["case"] == "lee-exact-draft" and correction["case"] == "lee-corrected-draft"
    runs = []
    for ack in ("played", "displayed", "played"):
        test = DraftJournalTests()
        try:
            test.setUp()
            assert isinstance(test.session, LocalVoiceSession)
            test.f.model.plan = {"reply": prior["reply"], "action": None}
            request = secrets.token_hex(12)
            gen, event, token = test.session.begin(prior["input"], browser_request=request)
            initial = test.session.generate(prior["input"], gen, event, token)
            assert initial["text"] == prior["reply"] and initial["action_id"] is None
            if ack == "played":
                assert test.session.acknowledge(gen, len(initial["text"]), complete=True)
            else:
                assert test.session.acknowledge_displayed(gen, request, len(initial["text"]))
            model_count = len(test.f.model.contexts)
            test.f.model.plan = {"reply": "Model should never run for this exact edit.", "action": None}
            started = time.perf_counter()
            gen, event, token = test.session.begin(correction["input"], browser_request=secrets.token_hex(12))
            reply = test.session.generate(correction["input"], gen, event, token)
            reply_ms = (time.perf_counter() - started) * 1000
            assert reply["text"] == correction["reply"] and reply["action_id"] is None
            assert reply["timing"]["model_ms"] == 0 and len(test.f.model.contexts) == model_count
            assert reply["timing"]["planning_path"] == "exact-draft-time-revision-v1"
            assert test.session.acknowledge(gen, len(reply["text"]), complete=True)
            with test.f.store.read_db() as db:
                assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == 0
            assert test.f.http.calls == []
            runs.append({"prior_ack": ack, "reply_ms": reply_ms, "timing": reply["timing"], "exact": True})
        finally:
            test.doCleanups()
    samples = [item["reply_ms"] for item in runs]
    return {
        "evidence": "deterministic integrated fixture replay of prior actual native wording; not new model or human playback",
        "source_sha256": NATIVE_REPORT_SHA256,
        "native_correction_reply_ms_one_observation": correction["reply_text_ms"],
        "exact_expected_reply": correction["reply"],
        "runs": runs,
        "median_ms": statistics.median(samples),
        "p95_nearest_rank_ms": max(samples),
        "spend": 0,
        "provider_calls": 0,
        "new_native_inference_calls": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    result = replay(args.source)
    (args.output / "report.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

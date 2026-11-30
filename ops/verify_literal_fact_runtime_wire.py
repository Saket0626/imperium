"""Verify the admitted launcher emits the exact accepted native synthetic wire.

This is fixture transport replay of previously observed synthetic raw bodies,
not an additional native inference, effect, or data-retention mechanism.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

import benchmark_literal_fact_quality as study
import benchmark_small_model_quality as quality
from imperium.pilot import literal_fact_composition as fact, reasoning
from imperium.pilot.local_voice import _studio_reasoner
from test_pilot_literal_composition import request_context
from test_pilot_reasoning import Response


def verify(root):
    report_path = root / "report.json"
    source = json.loads(report_path.read_text(encoding="utf-8"))
    assert source["complete"] and source["child_reaped"] and source["later_socket_closed"]
    assert source["source_unchanged"] and source["fact_sources_unchanged"]
    assert source["fact_quality"]["known_and_new_holdouts_accepted"]
    config = json.loads((root / "model.json").read_text(encoding="utf-8"))["reasoning"]
    expected = {(phase, case.id): case.text for phase, cases in study.CASES.items() for case in cases}
    profiles = dict(zip(study.PHASES, ("butler", "friend")))
    rows = []
    for row in source["rows"]:
        if row["mode"] != "candidate":
            continue
        assert row["pass"] and row["input"] == expected.pop((row["phase"], row["case"]))
        original = row["observations"][0]
        assert len(row["observations"]) == 1 and len(original["actual_body_validation"]) == 1
        raw = original["actual_body_validation"][0]["raw"]
        metadata = original["requests"][0]
        model = _studio_reasoner(
            config, "fixture-key", None, owner_local_review=True, owner_offline=False, crew_timezone=None
        )
        try:
            metrics = {}
            with patch.object(
                reasoning, "_stream_local", return_value=Response({"action": None, "reply": raw})
            ) as stream:
                rendered, _ = model.respond(
                    **request_context(row["input"], profile=profiles[row["phase"]]), metrics=metrics
                )
            wire = stream.call_args.args[1]
            current = quality.request_metadata(wire)
            checks = {
                "actual_launcher_selector": model._literal_fact_body is True,
                "single_fixture_transport": stream.call_count == 1,
                "system_sha256_exact": sha256(wire["messages"][0]["content"].encode()).hexdigest()
                == metadata["system_sha256"],
                "schema_sha256_exact": current["schema_sha256"] == metadata["schema_sha256"],
                "request_bytes_exact": current["request_bytes"] == metadata["request_bytes"],
                "user_envelope_exact": wire["messages"][-1]["content"]
                == fact.fact_envelope(row["input"]).message(),
                "native_render_exact": rendered == original["plan"],
                "validated_body": metrics.get("literal_fact_body") == "rendered",
                "no_topic_prefix": not metrics.get("literal_topic_prefix_cache"),
            }
            assert all(checks.values()), (row["case"], checks)
            rows.append({"case": row["case"], "checks": checks})
        finally:
            model.close()
    assert not expected and len(rows) == 4
    return {
        "v": 1,
        "native_report_sha256": sha256(report_path.read_bytes()).hexdigest(),
        "source_sha256": {
            str(p): sha256(p.read_bytes()).hexdigest()
            for p in (
                Path(reasoning.__file__),
                Path(fact.__file__),
                Path("prototype/imperium/pilot/local_voice.py"),
            )
        },
        "all_pass": True,
        "rows": rows,
        "actual_native_model_calls": 0,
        "provider_calls": 0,
        "spend": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-dir", type=Path, required=True)
    args = parser.parse_args()
    root = args.report_dir.resolve()
    if not root.is_relative_to(study.driver.studio.PRIVATE.resolve()) or not root.is_dir():
        raise ValueError("existing-private-report-directory-required")
    report = verify(root)
    destination = root / "post-selector-wire.json"
    payload = json.dumps(report, indent=2)
    if destination.exists() and destination.read_text(encoding="utf-8") != payload:
        raise RuntimeError("post-selector-wire-evidence-already-exists-and-differs")
    if not destination.exists():
        destination.write_text(payload, encoding="utf-8")
    print(
        f"{len(report['rows'])}/4 actual launcher fixture wire matches; 0 calls; SHA256 {sha256(destination.read_bytes()).hexdigest()}"
    )


if __name__ == "__main__":
    main()

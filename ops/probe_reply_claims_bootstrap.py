"""Small matched fixture bootstrap comparison, never the full claim corpus."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from probe_reply_claims import FixtureTemplate, SUITE, run


def projection(row):
    """Compare graded effects, literal replies and journal state, not timings/IDs."""
    response = row["response"]
    guard = response.get("timing", {}).get("model_guard", response.get("model_guard"))
    return {
        "case": row["case"],
        "profile": row["profile"],
        "channel": row["channel"],
        "fixture": row["fixture"],
        "checks": row["checks"],
        "pass": row["pass"],
        "reply": response.get("text", response.get("reply")),
        "model_guard": guard,
        "messages": [
            {key: message.get(key) for key in ("role", "content", "created", "journal_reply")}
            for message in row["messages"]
        ],
        "tasks": [
            {key: task.get(key) for key in ("kind", "state", "stage", "attempts", "error", "created", "due")}
            for task in row["tasks"]
        ],
    }


def prove_isolation():
    with TemporaryDirectory(prefix="vance-claim-template-isolation-") as folder:
        base = Path(folder)
        template = FixtureTemplate(base / "template.sqlite3", "butler")
        if not template.supported:
            return False
        first, method = template.fresh_case(base / "first.sqlite3")
        assert method == "template"
        assert first.receive("fixture", "isolation-fixture", "A disposable independent turn.") == "accepted"
        with first.read_db() as db:
            assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 1
        second, method = template.fresh_case(base / "second.sqlite3")
        assert method == "template" and first.path != second.path != template.store.path
        with second.read_db() as db:
            for table in ("tasks", "messages", "receipts", "schedules", "usage"):
                assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        assert (base / "template.sqlite3").read_bytes() == template.snapshot
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--order", choices=("fresh-first", "template-first"), default="fresh-first")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("use a new report path to preserve evidence")
    raw = SUITE.read_bytes()
    original = json.loads(raw)
    # One allowed and one blocked original case; both real channel paths.
    selected = [
        next(case for case in original["cases"] if case["blocked"] is value) for value in (False, True)
    ]
    suite = {**original, "cases": selected}
    isolation = prove_isolation()
    order = ("first", "second")
    modes = ("fresh", "template") if args.order == "fresh-first" else ("template", "fresh")
    compared = {mode: run(suite, profiles=("butler",), bootstrap=mode) for mode in modes}
    fresh, template = compared["fresh"], compared["template"]
    equivalent = [projection(row) for row in fresh["records"]] == [
        projection(row) for row in template["records"]
    ]
    template_used = all(row["bootstrap_mode"] == "template" for row in template["records"])
    passed = isolation and equivalent and template_used and fresh["passed"] == template["passed"] == 4
    report = {
        "suite_sha256": hashlib.sha256(raw).hexdigest(),
        "selected_case_ids": [case["id"] for case in selected],
        "order": dict(zip(order, modes, strict=True)),
        "isolated_template_mutation": isolation,
        "graded_projection_equivalent": equivalent,
        "template_used_for_all_cases": template_used,
        "passed": passed,
        "fresh_bootstrap_ms": sum(row["bootstrap_ms"] for row in fresh["records"]),
        "template_bootstrap_ms_including_init": sum(row["bootstrap_ms"] for row in template["records"])
        + sum(item["elapsed_ms"] for item in template["template_initializations"]),
        "fresh_wall_ms": fresh["wall_ms"],
        "template_wall_ms": template["wall_ms"],
        "fresh": fresh,
        "template": template,
        "evidence": "four matched original cases per strategy; independent disposable journals; no inference or providers; sequential order and uncontrolled host load",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: val for key, val in report.items() if key not in {"fresh", "template"}}))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

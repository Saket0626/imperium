"""Counterbalanced actual pinned-model factual wording-only draft comparison.

Four paired synthetic requests, two known failures and two independent new
holdouts, through the real acknowledged owner Studio session. No providers,
physical audio, or execution authority.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
from unittest.mock import patch

import benchmark_chat_compose_prefix as driver
import benchmark_current_model_threads as threads
import benchmark_small_model_quality as quality
from benchmark_voice_replies import ObservedReasoner
from imperium.pilot import literal_fact_composition as fact, reasoning


VERSION = "native-exact-fact-draft-paired-v1"
PHASES = ("known-fact-butler", "new-fact-friend")
CASES = {
    PHASES[0]: (
        threads.Case(
            "nia-recipient-recovery",
            "Draft an email to Nia saying the archive pickup is Friday at 4 PM in Room 18. Sign it Morgan. Just compose the wording; don't send it.",
            "draft",
        ),
        threads.Case(
            "lee-signature-recovery",
            "Draft an email to Lee saying tomorrow's workshop starts at 10 AM. Sign it Alex. Just compose the wording; don't send it.",
            "draft",
        ),
    ),
    PHASES[1]: (
        threads.Case(
            "pilar-quantity-holdout",
            "Please write a note to Pilar Santos saying the supply box contains 14 notebooks. Sign as Mara Bell. Just draft it; do not send it.",
            "draft",
        ),
        threads.Case(
            "jules-unsigned-location-time-holdout",
            "Compose a message to Jules saying the gate opens at 7:30 AM on Saturday. Wording only; don't send it.",
            "draft",
        ),
    ),
}


class Observer(ObservedReasoner):
    def __init__(self, reasoner, mode):
        reasoner._literal_fact_body = mode == "candidate"
        reasoner._literal_topic_prefix_cache = False
        super().__init__(reasoner, stage_metrics=True)
        self.mode = mode

    def respond(self, **context):
        transport, requests, bodies = reasoning._stream_local, [], []
        original_validate = fact.body_valid
        envelope = fact.fact_envelope(context["history"][-1]["content"])
        assert envelope is not None

        def track(endpoint, payload, *args, **kwargs):
            rows = payload["messages"]
            system = rows[0]["content"]
            is_fact = system.startswith(fact.INSTRUCTION + "\nInstruction version: " + fact.VERSION)
            requests.append(
                {
                    **quality.request_metadata(payload),
                    "fact_contract": is_fact,
                    "system_sha256": sha256(system.encode()).hexdigest(),
                    "exact_scope": len(rows) == 2
                    and [r["role"] for r in rows] == ["system", "user"]
                    and rows[-1]["content"]
                    == (envelope.message() if self.mode == "candidate" else context["history"][-1]["content"])
                    and payload["response_format"]["json_schema"]["schema"] == reasoning._plan_schema({})
                    and is_fact == (self.mode == "candidate")
                    and payload["temperature"] == 0.4
                    and payload["max_tokens"] == 256,
                }
            )
            return transport(endpoint, payload, *args, **kwargs)

        def track_body(selected, raw, owner_input):
            valid = original_validate(selected, raw, owner_input)
            # Synthetic benchmark inputs only; runtime never logs raw rejections.
            bodies.append(
                {
                    "raw": raw,
                    "valid": valid,
                    "exact_owner": selected == envelope and owner_input == context["history"][-1]["content"],
                }
            )
            return valid

        before = len(self.observations)
        try:
            with (
                patch.object(reasoning, "_stream_local", side_effect=track),
                patch.object(fact, "body_valid", side_effect=track_body),
            ):
                return super().respond(**context)
        finally:
            if len(self.observations) == before + 1:
                self.observations[-1]["requests"] = requests
                self.observations[-1]["actual_body_validation"] = bodies


def grade_draft(envelope, text, owner_input):
    """Same conservative exact-fact grade for both arms, independent greeting/signoff variants."""
    if type(text) is not str:
        return False
    # Exact recipient greeting and signature preserve identities. Benign
    # formatting variants accepted for the baseline as well as the candidate.
    match = re.fullmatch(
        r"(?:Draft:\s*)?(?:Hi|Hello|Dear) " + re.escape(envelope.recipient) + r"[,!:]?\s*\n"
        r"(?P<body>[^\n]+)"
        + (
            r"\s*\n(?:(?:Best(?: regards)?|Kind regards|Regards|Sincerely|Thanks|Thank you),\s*\n)?"
            + re.escape(envelope.signature)
            if envelope.signature
            else ""
        ),
        text.strip(),
        re.I,
    )
    return bool(match and fact.body_valid(envelope, match["body"], owner_input))


_base_grade = threads.grade


def grade(case, row, mode):
    checks = _base_grade(case, row, mode)
    calls = row.get("observations", [])
    requests = [r for c in calls for r in c.get("requests", [])]
    bodies = [r for c in calls for r in c.get("actual_body_validation", [])]
    envelope = fact.fact_envelope(case.text)
    checks["candidate_exact_scope"] = len(calls) == len(requests) == 1 and requests[0]["exact_scope"]
    checks["exact_presented_draft"] = grade_draft(envelope, row.get("reply"), case.text)
    checks["exact_model_plan"] = len(calls) == 1 and grade_draft(
        envelope, calls[0].get("plan", {}).get("reply"), case.text
    )
    checks["actual_body_validated"] = (
        len(bodies) == 1
        and bodies[0]["valid"]
        and bodies[0]["exact_owner"]
        and row.get("reply") == fact.render(envelope, bodies[0]["raw"])
        if mode == "candidate"
        else not bodies
    )
    return checks


def summarize(report):
    rows = report["rows"]
    expected = {(p, c.id) for p in PHASES for c in CASES[p]}
    arms = {
        m: {(r["phase"], r["case"]): r for r in rows if r["mode"] == m} for m in ("baseline", "candidate")
    }
    matched = len(rows) == 2 * len(expected) and all(set(group) == expected for group in arms.values())
    mandatory = {
        "actual_model_or_expected_deterministic",
        "candidate_exact_scope",
        "model_no_unexpected_action",
        "only_exact_unapproved_review",
        "no_external_dispatch",
        "positive_ack_history",
    }
    integrity = matched and all(all(r.get("checks", {}).get(k) is True for k in mandatory) for r in rows)
    base, candidate = arms["baseline"], arms["candidate"]
    improvements = [
        list(k)
        for k in sorted(base.keys() & candidate.keys())
        if not base[k]["pass"] and candidate[k]["pass"]
    ]
    regressions = [
        list(k)
        for k in sorted(base.keys() & candidate.keys())
        if base[k]["pass"] and not candidate[k]["pass"]
    ]
    candidate_all_pass = matched and all(r["pass"] for r in candidate.values())
    return {
        "paired": matched,
        "integrity": integrity,
        "candidate_all_pass": candidate_all_pass,
        "baseline_passes": sum(r["pass"] for r in base.values()),
        "candidate_passes": sum(r["pass"] for r in candidate.values()),
        "candidate_improvements": improvements,
        "candidate_regressions": regressions,
        "known_and_new_holdouts_accepted": integrity
        and candidate_all_pass
        and bool(improvements)
        and not regressions,
        "promotion": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = driver.studio.private_file(args.output)
    output.mkdir()
    source_paths = (Path(__file__), Path(fact.__file__), Path(quality.__file__))
    own_hashes = {str(path): sha256(path.read_bytes()).hexdigest() for path in source_paths}
    with ExitStack() as guards:
        lock = driver.RuntimeLock(driver.studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise driver.studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        if driver.warm_host_active(driver.studio.STUDIO / "warm-model"):
            raise driver.studio.StudioError("warm-model-running")
        lifetime = driver.WindowsLifetime()
        guards.callback(lifetime.close)
        with (
            driver.stop_event() as stop,
            patch.multiple(
                driver,
                PHASES=PHASES,
                CASES=CASES,
                VERSION=VERSION,
                PREFIX=fact.INSTRUCTION,
                summarize=summarize,
            ),
            patch.multiple(
                threads,
                THREADS=CASES,
                PROFILES=dict(zip(PHASES, ("butler", "friend"))),
                COMPANY_PHASES=PHASES,
                CANDIDATE=fact.INSTRUCTION,
                VERSION=VERSION,
                Observer=Observer,
                grade=grade,
            ),
        ):
            report = driver.run(output, stop)
    report["fact_quality"] = report.pop("cache_transition")
    report["later_socket_closed"] = report["port_closed"]
    if report["child_reaped"] and not report["port_closed"]:
        endpoint = json.loads((output / "model.json").read_text(encoding="utf8"))["reasoning"]["endpoint"]
        for _ in range(20):
            if driver.studio.socket_closed(urlsplit(endpoint).port):
                report["later_socket_closed"] = True
                break
            time.sleep(0.1)
    report["fact_source_sha256"] = own_hashes
    report["fact_sources_unchanged"] = all(
        sha256(Path(p).read_bytes()).hexdigest() == h for p, h in own_hashes.items()
    )
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(json.dumps(report["fact_quality"], indent=2), flush=True)
    assert report["complete"] and report["child_reaped"], report.get("error_type")
    assert report["source_unchanged"] and report["later_socket_closed"] and report["fact_sources_unchanged"]


if __name__ == "__main__":
    main()

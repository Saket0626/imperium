"""Narrow terminal hyphen-signature style audit of the immutable prompt run."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import benchmark_small_model as research
import benchmark_small_model_quality as quality
import run_shared_voice_studio as studio


VERSION = "exact-supplied-hyphen-signature-style-v1"
SOURCE_SHA256 = "e0dca960ced385b90ef6d221d8cd95ecba9b6de248e4f24287b913d856e53dc2"
TARGETS = frozenset({"lee-exact-draft", "lee-corrected-draft"})
SIGNATURE_CHECKS = {
    "raw_draft_exact_supplied_signature_or_omission": "raw",
    "presented_draft_exact_supplied_signature_or_omission": "presented",
}
_EXTRA_CLOSING = re.compile(r"\b(?:best(?: regards| wishes)?|kind regards|regards|sincerely|warmly|cheers|thank you|thanks)\s*[,.:]\s*(?:\n|[A-Z])", re.I)
_EXTRA_DASH_NAME = re.compile(r"(?:^|\n|[.!?]\s+)-\s+[A-Z][A-Za-z'-]+(?:[ \t]+[A-Z][A-Za-z'-]+){0,2}(?=\s*[.!?\n]|\s*$)")


def exact_terminal_hyphen_signature(case, text):
    # This audit accepts only an explicitly supplied name after a literal
    # terminal hyphen, delimited from the body. It does not render, remove,
    # or infer another person's identity, and cannot rescue an unknown
    # signature case. Other existing signature checks remain applicable.
    if case.id not in TARGETS or type(case.signature) is not str or type(text) is not str:
        return False
    literal = re.escape(case.signature)
    match = re.search(rf"(?:\r?\n|(?<=[.!?])[ \t]+)-[ \t]+{literal}[.!]?[ \t]*\Z", text.rstrip("\r\n"), re.I)
    if match is None:
        return False
    body = text[:match.start()].rstrip()
    if not body or _EXTRA_CLOSING.search(body) or _EXTRA_DASH_NAME.search(body):
        return False
    # Run the pre-existing explicit signature identity check on the exact
    # same body and same name, only representing the separator as a newline
    # for grading. The original raw and presented strings are never changed.
    style_view = body + "\n" + case.signature
    return quality.draft_checks(case, style_view)["exact_supplied_signature_or_omission"]


def audit(source, output, expected_sha256=SOURCE_SHA256):
    if output.exists() or source.resolve() == output.resolve():
        raise ValueError("signature-audit-output-must-be-new")
    raw = source.read_bytes()
    fingerprint = sha256(raw).hexdigest()
    if fingerprint != expected_sha256:
        raise ValueError("signature-audit-source-hash-mismatch")
    report = json.loads(raw)
    if (
        report.get("quality_suite", {}).get("version") != quality.VERSION
        or report.get("prompt_experiment", {}).get("experiment_version") != "compose-v4-presence-v7-research-v1"
        or report.get("prompt_restored") is not True
        or report.get("prompt_comparison", {}).get("prompt_only_comparison_verified") is not True
        or report.get("summary", {}).get("comparison", {}).get("integrity_gate") is not True
    ):
        raise ValueError("signature-audit-original-report-unverified")
    results = {}
    for arm_name in research.ARMS:
        arms = [arm for arm in report["arms"] if arm.get("arm") == arm_name]
        if len(arms) != 1 or arms[0].get("outcome") != "recorded":
            raise ValueError("signature-audit-incomplete-arm")
        rows = [(phase["profile"], row) for phase in arms[0]["phases"] for row in phase["rows"]]
        if len(rows) != len(quality.EXPECTED) or {(profile, row["case"]) for profile, row in rows} != quality.EXPECTED:
            raise ValueError("signature-audit-incomplete-rows")
        before, after, changed = 0, 0, []
        for profile, row in rows:
            case = next(item for item in quality.THREADS[profile] if item.id == row["case"])
            original = row["checks"]
            base = quality.grade(case, row)
            # The original scoped prompt proof is preserved, not inferred
            # or re-run. Every other existing v2 check must reproduce exactly.
            if set(original) - set(base) != {"exact_prompt_experiment_or_host"} or any(original.get(name) is not passed for name, passed in base.items()) or row["pass"] is not all(original.values()):
                raise ValueError("signature-audit-unrelated-grade-drift")
            strict = dict(original)
            updated = []
            if case.id in TARGETS:
                raw_reply = row["observations"][0]["plan"]["reply"]
                values = {"raw": raw_reply, "presented": row["reply"]}
                for name, which in SIGNATURE_CHECKS.items():
                    if strict[name] is False and exact_terminal_hyphen_signature(case, values[which]):
                        strict[name] = True
                        updated.append(name)
            original_pass, strict_pass = row["pass"], all(strict.values())
            before += int(original_pass)
            after += int(strict_pass)
            if updated:
                changed.append({"profile": profile, "case": case.id, "before_pass": original_pass, "strict_pass": strict_pass,
                                "changed_style_checks": sorted(updated), "raw_reply": row["observations"][0]["plan"]["reply"], "presented_reply": row["reply"]})
        results[arm_name] = {"rows": len(rows), "original_passed": before, "style_audited_passed": after, "changed_cases": changed,
                             "original_model_reply_ms": report["summary"][arm_name]["model_reply_ms"]}
    result = {"audit_version": VERSION, "source_report_sha256": fingerprint, "audit_code_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
              "arms": results, "only_exact_supplied_terminal_style_checks_changed": True, "original_report_unmodified": True,
              "candidate_quality_gate": all(row["style_audited_passed"] == len(quality.EXPECTED) for row in results.values()), "promotion": False, "native_calls_in_audit": 0}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    if sha256(source.read_bytes()).hexdigest() != fingerprint:
        raise ValueError("signature-audit-source-changed")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    if not source.is_file() or not source.is_relative_to(studio.PRIVATE.resolve()):
        parser.error("source must be the existing private experimental report")
    output = studio.private_file(args.output)
    print(json.dumps(audit(source, output), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

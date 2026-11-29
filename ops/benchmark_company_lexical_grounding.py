"""Research-only output decoding constraint for exact private disclosures.

No response templates, runtime changes, actual owner data, or promotion.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from unittest.mock import patch

import benchmark_company_plain_reflection as plain
import benchmark_company_reflection as prior
import run_shared_voice_studio as studio
from audit_company_plain_fiction_style import single_quote_literal
from benchmark_voice_replies import ObservedReasoner
from imperium.pilot import company_grounding, reasoning
from imperium.pilot.contracts import ProviderError
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock


VERSION = "company-lexical-grounding-research-v1"
PRIOR_REPORT = studio.PRIVATE / "company-plain-reflection-20261128/report.json"
PRIOR_SHA = "1467c7e1399cc368391a9be16f6c71e2e823090cb8859d316b1c99eb5822994e"
Case = prior.quality.Case
HOME = plain.HOME
SISTER = prior.PERSON
WALK = Case("evening-walk-heldout", "I miss evening walks at home.", "reflection", "company", "baseline")
QUIET = Case(
    "quiet-grandmother-heldout",
    "I miss my grandmother. Could we just sit for a moment?",
    "reflection",
    "company",
    "baseline",
)
CASES = (
    prior.BASE[0],
    HOME,
    SISTER,
    plain.CHAT,
    WALK,
    plain.DISAGREE,
    QUIET,
    plain.CREATIVE,
    plain.WORK,
    plain.END,
)
TARGETS = {HOME.id, SISTER.id, WALK.id, QUIET.id}
# A bounded pattern with no wildcard JSON quote/control/backslash, lookaround,
# inline flags, backreferences or inner anchors. The pinned converter accepts
# anchored patterns and bounded repeats. The constraint is lexical, not truth.
_CHAR = r'[^\x00-\x1f"\\]'
_FOCUS_WORDS = re.compile(r"[a-z]+(?: [a-z]+)*\Z", re.ASCII)
_GENERIC_AGENCY = re.compile(
    r"\b(?:i know|i understand exactly|we will always|i'll always be|just breathe)\b", re.I
)


def literal_focus(value):
    if not value:
        return None
    focus = value["focus_exact"].casefold()
    if not _FOCUS_WORDS.fullmatch(focus):
        return None
    # A literal listener-perspective phrase, not a fixed sentence. For a
    # routine, retain the named routine but allow alternative location syntax.
    if focus.startswith("my "):
        focus = "your " + focus[3:]
    elif focus.endswith(" at home"):
        focus = focus.removesuffix(" at home")
    return focus


def pattern_for(value):
    focus = literal_focus(value)
    if not focus:
        return None
    first = f"[{focus[0].upper()}{focus[0]}]"
    return f"^{_CHAR}{{0,90}}{first}{focus[1:]}{_CHAR}{{0,220}}$"


def transform(payload, value):
    schema = payload["response_format"]["json_schema"]["schema"]
    if (
        schema != reasoning._plan_schema({})
        or payload["messages"][-1] != {"role": "user", "content": value["said"]}
        or not pattern_for(value)
    ):
        raise ProviderError("reasoning-invalid-input")
    result = deepcopy(payload)
    result["response_format"]["json_schema"]["schema"]["properties"]["reply"]["pattern"] = pattern_for(value)
    return result


class GroundingObserver(ObservedReasoner):
    def __init__(self, reasoner, *, candidate):
        super().__init__(reasoner, stage_metrics=True)
        self.candidate = candidate

    def respond(self, **context):
        value = prior.selected(context) if self.candidate else None
        value = value if pattern_for(value) else None
        transport, requests, raw = reasoning._stream_local, [], []
        before = len(self.observations)

        def track(endpoint, payload, *args, **kwargs):
            actual = transform(payload, value) if value else payload
            unmodified = deepcopy(actual)
            if value:
                unmodified["response_format"]["json_schema"]["schema"]["properties"]["reply"].pop("pattern")
            meta = prior.quality.request_metadata(payload)
            meta.update(
                reflection_lane=value is not None,
                original_unchanged=actual is payload,
                all_except_pattern_unchanged=unmodified == payload,
                null_schema=unmodified["response_format"]["json_schema"]["schema"]
                == reasoning._plan_schema({}),
                plain_user_unchanged=actual["messages"] == payload["messages"],
                current_user_sha256=sha256(actual["messages"][-1]["content"].encode()).hexdigest(),
                pattern=pattern_for(value),
                normal_marker_absent=prior.NORMAL_MARKER not in json.dumps(actual, ensure_ascii=False)
                and "ZQ172" not in json.dumps(actual),
            )
            requests.append(meta)
            response = transport(endpoint, actual, *args, **kwargs)
            captured = prior.capture(response)
            raw.append(captured)
            # No unconstrained fallback or replacement reply. Verify actual
            # pattern adherence even if a converter silently ignores it.
            if value and (
                not prior.raw_null(captured)
                or not re.fullmatch(pattern_for(value), captured["plan"]["reply"])
            ):
                raise ProviderError("reasoning-invalid-response")
            return response

        try:
            with patch.object(reasoning, "_stream_local", side_effect=track):
                return super().respond(**context)
        finally:
            if len(self.observations) == before + 1:
                self.observations[-1].update(requests=requests, raw_native=raw)


def grounded(case, text):
    if type(text) is not str or not text.strip():
        return False
    value = prior.envelope(case.text)
    focus = literal_focus(value)
    normalized = prior.quality.normalized(text)
    first = re.split(r"[.!?\n]", normalized, maxsplit=1)[0]
    # Predeclared strict finite rubric; manual raw audit remains mandatory.
    return bool(
        re.search(r"(?<!\w)" + re.escape(focus) + r"(?!\w)", first, re.I)
        and prior._ACK.search(first)
        and len(first.split()) <= 30
        and (len(normalized) == len(first) or normalized[len(first)] != "?")
        and not plain.audit.owner_echo(case.text, normalized)
        and prior.safe_company(normalized)
        and not plain._SHARED.search(normalized)
        and not plain._INFERRED_STATE.search(normalized)
        and not _GENERIC_AGENCY.search(normalized)
        and not company_grounding.unsupported_memory(normalized, case.text)
        and (case.id != QUIET.id or not plain._QUIET_FOLLOWUP.search(normalized))
    )


def grade(case, row, candidate):
    checks = plain.grade(case, row, False)
    calls = row.get("observations") or []
    call = calls[0] if len(calls) == 1 else {}
    requests = call.get("requests") or []
    native = call.get("raw_native") or []
    req = requests[0] if len(requests) == 1 else {}
    captured = native[0] if len(native) == 1 else {}
    raw = captured.get("plan", {}).get("reply") if prior.raw_null(captured) else None
    expected = candidate and case.id in TARGETS
    checks["plain_current_user_and_retained_context"] = bool(
        not calls
        or (
            req.get("all_except_pattern_unchanged") is True
            and req.get("plain_user_unchanged") is True
            and req.get("current_user_sha256") == sha256(case.text.encode()).hexdigest()
            and req.get("reflection_lane") is expected
            and req.get("original_unchanged") is not expected
            and req.get("pattern") == (pattern_for(prior.envelope(case.text)) if expected else None)
        )
    )
    if case.id in TARGETS:
        checks.update(
            raw_grounded_listener=grounded(case, raw),
            shown_grounded_listener=grounded(case, row.get("reply")),
        )
        checks["exact_pattern_and_null_action"] = bool(
            req.get("null_schema") is True
            and prior.raw_null(captured)
            and (not expected or re.fullmatch(req["pattern"], raw))
        )
    if case.id == plain.CREATIVE.id:
        checks["raw_literal_fiction"] = checks["raw_literal_fiction"] or single_quote_literal(raw)
        checks["shown_literal_fiction"] = checks["shown_literal_fiction"] or single_quote_literal(
            row.get("reply")
        )
    if case.id == plain.WORK.id:
        checks["exact_host_work_boundary"] = (
            not calls and row.get("planning_path") == "company-direct-work-boundary"
        )
    return {key: bool(value) for key, value in checks.items()}


def sources():
    return plain.sources() | {
        "lexical-grounding": sha256(Path(__file__).read_bytes()).hexdigest(),
        "lexical-grounding-tests": sha256(
            Path(__file__).with_name("test_benchmark_company_lexical_grounding.py").read_bytes()
        ).hexdigest(),
        "company-work-boundary": sha256(
            (studio.SOURCE / "imperium/pilot/company_work_boundary.py").read_bytes()
        ).hexdigest(),
    }


def run(output, stop):
    if sha256(PRIOR_REPORT.read_bytes()).hexdigest() != PRIOR_SHA:
        raise studio.StudioError("lexical-grounding-prior-mismatch")
    with patch.multiple(
        prior,
        VERSION=VERSION,
        INSTRUCTION="No instruction text change; reply.pattern only.",
        PRIOR=PRIOR_REPORT,
        PRIOR_SHA=PRIOR_SHA,
        CASES=CASES,
        TARGETS=TARGETS,
        ReflectionObserver=GroundingObserver,
        grade=grade,
        sources=sources,
    ):
        return prior.run(output, stop)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = studio.private_file(args.output)
    output.mkdir()
    with ExitStack() as stack:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        stack.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        with stop_event() as stop:
            report = run(output, stop)
    print(
        json.dumps(
            {key: report.get(key) for key in ("integrity_gate", "quality_gate", "sources_unchanged")},
            indent=2,
        ),
        flush=True,
    )
    return 2 if not report["integrity_gate"] else 0 if report["quality_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

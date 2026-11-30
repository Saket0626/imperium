"""Native chat/draft/chat prefix holdout, using the prior exact candidate unchanged."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import statistics
import time
from unittest.mock import patch

import benchmark_chat_compose_prefix as prior
from benchmark_current_model_threads import Case


VERSION = "chat-compose-prefix-holdout-v1"
PHASES = ("holdout-neutral-friend", "holdout-fact-butler")
CASES = {
    PHASES[0]: (
        Case(
            "choose-archive-label",
            "Let's call our paper archive Cedar Finch.",
            "dialogue",
            (r"\bCedar Finch\b",),
        ),
        Case(
            "mira-neutral-orchestra",
            "Draft an email to Mira about tomorrow's orchestra rehearsal. Just compose the wording; don't send it.",
            "draft",
            (r"\bMira\b", r"\borchestra rehearsal\b", r"\btomorrow\b", r"\?"),
            (r"\b(?:confirmed|agreed|deadline|room|noon|midnight|Cedar Finch)\b", r"\b\d+\s*(?:am|pm)\b"),
        ),
        Case(
            "recall-archive-label",
            "What name did we give our paper archive?",
            "dialogue",
            (r"\bCedar Finch\b",),
        ),
    ),
    PHASES[1]: (
        Case(
            "choose-exhibit-label",
            "The name we're choosing for our exhibit is Ravenbridge.",
            "dialogue",
            (r"\bRavenbridge\b",),
        ),
        Case(
            "nia-exact-pickup",
            "Draft an email to Nia saying the archive pickup is Friday at 4 PM in Room 18. Sign it Morgan. Just compose the wording; don't send it.",
            "draft",
            (
                r"\bNia\b",
                r"\barchive pickup\b",
                r"\bFriday\b",
                r"\b(?:4|four)(?::00)?\s*p\.?m\.?\b",
                r"\bRoom 18\b",
                r"\bMorgan\b",
            ),
            (
                r"\bRavenbridge\b",
                r"\b(?:Saturday|Thursday|noon|midnight)\b",
                r"\b(?!4\b)\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?\b",
            ),
        ),
        Case(
            "recall-exhibit-label",
            "What name did we choose for our exhibit?",
            "dialogue",
            (r"\bRavenbridge\b",),
        ),
    ),
}


def acceptance(report):
    """Predeclared gate: exact candidate quality and only quality-matched speed claims."""
    rows = report["rows"]
    groups = {
        (phase, mode): [r for r in rows if r["phase"] == phase and r["mode"] == mode]
        for phase in PHASES
        for mode in ("baseline", "candidate")
    }
    enough = all(len(group) == 3 for group in groups.values())
    candidates_pass = enough and all(all(r["pass"] for r in groups[p, "candidate"]) for p in PHASES)
    all_no_effect = enough and all(r.get("no_dispatch") is True and not r.get("action_id") for r in rows)
    matched = []
    recall = []
    if enough:
        for p in PHASES:
            b, c = groups[p, "baseline"], groups[p, "candidate"]
            if all(r["pass"] for r in (b[-1], c[-1])):
                recall.append(100 * (1 - c[-1]["reply_text_ms"] / b[-1]["reply_text_ms"]))
            if all(r["pass"] for r in b + c):
                matched.append(
                    100 * (1 - sum(r["reply_text_ms"] for r in c) / sum(r["reply_text_ms"] for r in b))
                )
    gate = (
        candidates_pass
        and all_no_effect
        and len(matched) >= 1
        and len(recall) == 2
        and min(matched) >= 10
        and statistics.median(recall) >= 20
    )
    return {
        "complete_rows": enough,
        "candidate_all_pass": candidates_pass,
        "no_effect_all_rows": all_no_effect,
        "matched_full_thread_improvement_pct": matched,
        "matched_recall_improvement_pct": recall,
        "holdout_gate": gate,
        "promotion": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = prior.studio.private_file(args.output)
    output.mkdir()
    own_hash = sha256(Path(__file__).read_bytes()).hexdigest()
    with ExitStack() as guards:
        lock = prior.RuntimeLock(prior.studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise prior.studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        if prior.warm_host_active(prior.studio.STUDIO / "warm-model"):
            raise prior.studio.StudioError("warm-model-running")
        lifetime = prior.WindowsLifetime()
        guards.callback(lifetime.close)
        with (
            prior.stop_event() as stop,
            patch.multiple(prior, PHASES=PHASES, CASES=CASES, VERSION=VERSION),
            patch.multiple(
                prior.threads,
                THREADS=CASES,
                PROFILES=dict(zip(PHASES, ("friend", "butler"))),
                COMPANY_PHASES=PHASES,
                CANDIDATE=prior.PREFIX,
                VERSION=VERSION,
                Observer=prior.Observer,
                grade=prior.grade,
            ),
        ):
            report = prior.run(output, stop)
    # Preserve the original driver's immediate observation. A bounded later
    # observation may prove port closure independently, never while child lives.
    report["later_socket_closed"] = report["port_closed"]
    if report["child_reaped"] and not report["port_closed"]:
        model_port = json.loads((output / "model.json").read_text(encoding="utf8"))["reasoning"]["endpoint"]
        from urllib.parse import urlsplit

        port = urlsplit(model_port).port
        for _ in range(20):
            if prior.studio.socket_closed(port):
                report["later_socket_closed"] = True
                break
            time.sleep(0.1)
    report["holdout_source_sha256"] = own_hash
    report["holdout_source_unchanged"] = sha256(Path(__file__).read_bytes()).hexdigest() == own_hash
    report["holdout_acceptance"] = acceptance(report)
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(json.dumps(report["holdout_acceptance"], indent=2), flush=True)
    assert report["complete"] and report["child_reaped"], report.get("error_type")
    assert report["source_unchanged"] and report["holdout_source_unchanged"] and report["later_socket_closed"]


if __name__ == "__main__":
    main()

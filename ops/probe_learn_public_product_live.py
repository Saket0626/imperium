"""One explicitly bounded public test of the production Learn SDK connector.

Uses the prior approved synthetic documentation question, disposable local
review/admission and private pinned SDK wheels. Never opens an owner Store,
loads credentials, calls a model or retries the public query.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import secrets
import time

from imperium.pilot import learn_public_provider as provider, learn_public_plan as plan
from imperium.pilot.contracts import ProviderError


ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / ".vance/microsoft-learn-mcp-20261201-pinned-query"
QUERY = "In .NET, what is a garbage collection generation and why does the managed heap use generations?"
KNOWN_RELEVANCE = (
    "/dotnet/standard/garbage-collection/fundamentals",
    "/dotnet/standard/automatic-memory-management",
)


def run(output):
    output = output.resolve()
    if not output.is_relative_to((ROOT / ".vance").resolve()):
        raise ValueError("private-new-output-required")
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        Path(__file__),
        ROOT / "prototype/imperium/pilot/learn_public_provider.py",
        ROOT / "prototype/imperium/pilot/learn_public_mcp_worker.py",
        ROOT / "prototype/imperium/pilot/learn_public_plan.py",
    ]
    hashes = {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sources}
    report = {
        "complete": False,
        "source_sha256": hashes,
        "live_public_lookup": True,
        "owner_data": False,
        "credentials": False,
        "model_calls": 0,
        "external_writes": 0,
        "spend": 0,
        "query": QUERY,
        "attempts": 0,
    }
    connector = None
    started = time.monotonic()
    try:
        assert provider.sdk_available(SDK)
        args = provider.canonical_arguments(provider.SEARCH, {"query": QUERY})
        admission = provider.admit(
            secrets.token_hex(16), 1, 2, args, public_learn_reviewed=True, now=time.monotonic()
        )
        connector = provider.LearnPublicConnector(admission, SDK, provider.LearnRateGate())
        report["attempts"] = 1
        evidence = connector.execute(provider.SEARCH, args, secrets.token_hex(16), lambda: True)
        assert plan.receipt_matches(admission, args, evidence)
        view = provider.transient_display(provider.SEARCH, args, evidence)
        assert view is not None and view["query"] == QUERY and view["answer_requested"] is False
        assert any(prefix in source["url"] for source in view["sources"] for prefix in KNOWN_RELEVANCE)
        audit = provider.durable_audit_receipt(provider.SEARCH, args, evidence)
        assert isinstance(audit, dict) and audit == {
            "provider": provider.PROVIDER,
            "operation": provider.SEARCH,
            "verified": True,
            "retrieved_at": evidence.retrieved_at,
            "provider_metadata_persisted": False,
        }
        serialized = json.dumps(audit, default=str, sort_keys=True)
        assert QUERY not in serialized and all(s["url"] not in serialized for s in view["sources"])
        # These are public source titles/URLs for this one synthetic test.
        # No provider raw content or actual owner text is persisted.
        report.update(
            complete=True,
            relevant_public_source=True,
            source_count=len(view["sources"]),
            official_sources=view["sources"],
            generic_audit_only=True,
            verified=evidence.verified,
            no_answer_requested=True,
            provider_dispatch_bound="one exact SDK search; retries fenced",
        )
    except ProviderError as error:
        report["failure_code"] = error.code
    except Exception as error:
        report["failure_type"] = type(error).__name__
    finally:
        if connector is not None:
            connector.close()
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        report["sources_unchanged"] = all(
            sha256((ROOT / name).read_bytes()).hexdigest() == h for name, h in hashes.items()
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = run(args.output)
    print(
        json.dumps(
            {
                key: result.get(key)
                for key in (
                    "complete",
                    "failure_code",
                    "failure_type",
                    "source_count",
                    "elapsed_seconds",
                    "attempts",
                    "spend",
                )
            },
            indent=2,
        )
    )
    assert result["complete"] and result["sources_unchanged"]

"""One selected live credential-free public read through the scheduled worker.

All identities, scheduling/approval messages, SMS submission and model are
disposable fixtures. No account credentials, other HTTP, or carrier access.
Run explicitly, not as part of the offline regression suite.
"""

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import time
from unittest.mock import patch
from zoneinfo import ZoneInfo

import requests

from imperium.pilot.public_briefing import SOURCES
from test_pilot_service import PilotServiceTests


FED = "https://www.federalreserve.gov/feeds/press_all.xml"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv"
PROBES = {
    "fed_releases": (FED, FED, "https://www.federalreserve.gov/feeds/feeds.htm", "Markets", "News"),
    "treasury_yields": (
        FRED,
        FRED + "?id=DGS2%2CDGS10",
        "https://fred.stlouisfed.org/series/DGS10",
        "News",
        "Markets",
    ),
}


def run(output, provider="fed_releases"):
    url, exact_url, official_source, missing_category, selected_category = PROBES[provider]
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "live_source_verified": False,
        "spend": 0,
        "evidence": "actual scheduled worker; public feed only; synthetic owner/model/SMS adapter",
        "official_source": official_source,
        "stages": [],
        "http": [],
    }

    def mark(stage):
        report["stages"].append(stage)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    paths = [
        Path("prototype/imperium/pilot") / name
        for name in ("public_briefing.py", "policy.py", "engine.py", "store.py")
    ]
    report["source_sha256"] = {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}
    assert SOURCES[provider].url == url
    send = requests.Session.send

    def guarded(session, request, **kwargs):
        assert not report["http"], "a second HTTP request is forbidden"
        assert request.url == exact_url and request.method == "GET" and request.body is None
        assert not session.trust_env and not kwargs.get("proxies")
        assert kwargs.get("allow_redirects") is False and kwargs.get("stream") is True
        assert not any(
            h.lower() in {"authorization", "proxy-authorization", "cookie"} for h in request.headers
        )
        row = {"route": provider, "started_at": datetime.now(timezone.utc).isoformat()}
        report["http"].append(row)
        started = time.monotonic()
        try:
            response = send(session, request, **kwargs)
            row.update(
                status=response.status_code,
                date_header_present="Date" in response.headers,
                content_type=response.headers.get("Content-Type", "").split(";", 1)[0],
            )
            return response
        except requests.RequestException as exc:
            row["error_type"] = type(exc).__name__
            raise
        finally:
            row["elapsed_ms"] = round((time.monotonic() - started) * 1000)
            mark("live-http-attempt")

    f = PilotServiceTests()
    with patch.object(requests.Session, "send", guarded):
        try:
            f.setUp()
            f.now = time.time()
            f.store.set_preferences(
                "owner",
                {"briefing_categories": ["news", "markets"], "briefing_public_sources": [provider]},
            )
            due = datetime.fromtimestamp(f.now, ZoneInfo("America/Chicago")) + timedelta(minutes=2)
            local_time = due.strftime("%H:%M")
            f.model.plan = {
                "reply": "",
                "action": {"name": "briefing.schedule", "arguments": {"local_time": local_time}},
            }
            assert f.post("Schedule a daily briefing at " + local_time, 90) == "200 OK"
            f.drain()
            action = f.action()["id"]
            assert f.store.task(action)["state"] == "proposed" and not report["http"]
            assert f.post("APPROVE " + action, 91) == "200 OK"
            f.drain()
            assert f.store.task(action)["state"] == "verified" and not report["http"]
            with f.store.read_db() as db:
                schedule = db.execute("SELECT * FROM schedules WHERE id=?", (action,)).fetchone()
                assert schedule["enabled"] and schedule["kind"] == "briefing"
                assert 0 < schedule["next_at"] - f.now <= 120
                due_epoch = schedule["next_at"]
            report["schedule_id"] = action
            report["pre_due_http"] = len(report["http"])
            mark("signed-fixture-review-created-local-schedule")
            f.sends.clear()
            model_count = len(f.model.contexts)
            # Advance only the disposable fixture clock to this actual schedule occurrence.
            f.now = due_epoch + 1
            report["due_fixture_utc"] = datetime.fromtimestamp(f.now, timezone.utc).isoformat()
            report["fixture_clock_ahead_seconds"] = round(f.now - time.time(), 2)
            f.pilot.tick_schedules()
            f.pilot.tick_schedules()
            f.drain()
            f.pilot.tick_schedules()
            f.drain()
            tasks = [t for t in f.store.status("owner")["tasks"] if t["kind"] == "briefing"]
            assert len(tasks) == 1 and tasks[0]["state"] == "verified"
            task = f.store.task(tasks[0]["id"])
            sources = task["result"]["sources"]
            assert len(sources) == 1 and sources[0]["source_url"] == url
            source = sources[0]
            assert len(report["http"]) == 1
            assert len(f.model.contexts) == model_count and not f.connector.calls
            body = " ".join(item["body"] for item in f.sends)
            assert f"{missing_category}: unavailable" in body and "VANCE briefing" in body
            if source["status"] == "ok":
                assert report["http"][0]["status"] == 200
                assert f"{selected_category} (retrieved" in body
                if provider == "fed_releases":
                    assert "Federal Reserve Board press releases" in body
                    if not source["records"]:
                        assert "No matching usable records" in body
                    else:
                        for record in source["records"]:
                            assert record["published_at"][:10] in body
                else:
                    assert "Federal Reserve H.15 daily yields via FRED" in body
                    for record in source["records"]:
                        assert record["title"] in body and record["observed_on"] in body
                        assert record["percent"] + "%" in body
                report["live_source_verified"] = True
            else:
                assert f"{selected_category}: unavailable" in body
            report.update(
                source_status=source["status"],
                retrieved_at_fixture=source["retrieved_at"],
                coverage=source["coverage"],
                max_age_seconds=source["max_age_seconds"],
                record_count=len(source["records"]),
                published_at=[r["published_at"] for r in source["records"] if "published_at" in r],
                observed_on=[
                    {"series": r["series"], "date": r["observed_on"]}
                    for r in source["records"]
                    if "observed_on" in r
                ],
                unavailable_category_disclosed=missing_category,
                occurrence_count=len(tasks),
                fixture_message_parts=len(f.sends),
                model_calls_during_worker=0,
                connected_provider_calls=0,
                actual_carrier_calls=0,
            )
            mark("single-scheduled-occurrence-and-truthful-fixture-reply")
        finally:
            f.doCleanups()
    report["source_unchanged"] = all(
        sha256(p.read_bytes()).hexdigest() == report["source_sha256"][p.name] for p in paths
    )
    assert report["source_unchanged"]
    report["complete"] = True
    mark("closed")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", choices=PROBES, default="fed_releases")
    args = parser.parse_args()
    run(args.output, args.source)

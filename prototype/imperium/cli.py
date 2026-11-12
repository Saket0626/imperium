"""Human CLI for explicitly synthetic fixture work. No general shell or listener."""
import argparse
import json
from pathlib import Path
import sys
import time

from .broker import Broker, Busy, Rejected
from .checker import check_scalar
from .source_day import SourceDayPlanner
from .personal_context import PersonalContext
from .reviewed_obligations import ReviewedObligations
from .local_model import _parse_json, ModelError

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "syllabus.txt"
DAY_FIXTURE = FIXTURE.parent / "day.json"


def review_json(text):
    try:
        if type(text) is not str or len(text.encode('utf-8')) > 8192:
            raise Rejected('review JSON bound')
        return _parse_json(text)
    except (ModelError, UnicodeError):
        raise Rejected('review JSON') from None


def demo(broker):
    broker.grant("syllabus", "source-fixture")
    broker.register_source("fixture:syllabus", FIXTURE.read_bytes(), "v1", "syllabus")
    plan = broker.plan("fixture:syllabus")
    for name in ("keep", "forget", "revoke"):
        broker.grant(name, "memory-fixture")
        broker.remember(name, "synthetic canary:" + name, name)
    before = broker.recall()
    broker.forget("forget")
    broker.revoke("revoke")
    restarted = Broker(broker.root)
    memory = restarted.recall()
    broker.grant("booking", "booking-fixture")
    task = broker.prepare({"venue": "Synthetic Tea Room", "date": "2030-06-12", "time": "18:00",
                           "timezone": "America/Chicago", "party_size": 2}, "booking", time.time() + 900)
    broker.admit(task["id"])
    task = broker.issue(task["id"])
    return {"status": broker.status(), "plan": plan, "scalar": check_scalar("2/4"),
            "memory_positive_before": before, "memory_after_restart": memory,
            "purge": "not-run", "task": task}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Imperium synthetic-only fixture companion")
    parser.add_argument("--state", type=Path, default=Path(__file__).resolve().parent.parent / ".state")
    commands = parser.add_subparsers(dest="command", required=True)
    reviewed = commands.add_parser('review-admit', help='explicit caller-reviewed source quote; no account or action')
    for field in ('id','citation','quote','human'):
        reviewed.add_argument('--'+field, required=True)
    reviewed = commands.add_parser('review-inspect', help='bounded metadata only, not content eligibility')
    reviewed.add_argument('--limit', type=int, default=50)
    for name in ('review-read','review-propose'):
        reviewed = commands.add_parser(name, help='selected local reviewed rows; no complete personal schedule')
        reviewed.add_argument('--id', action='append', required=True)
        if name == 'review-propose':
            reviewed.add_argument('--now', required=True)
            reviewed.add_argument('--until', required=True)
    reviewed = commands.add_parser('review-forget', help='logical exclusion, no byte purge')
    reviewed.add_argument('--id', required=True)
    for name in ("status", "demo", "recall"):
        commands.add_parser(name)
    inspect = commands.add_parser("inspect", help="bounded synthetic grant/task/memory/source metadata")
    inspect.add_argument("--limit", type=int, default=50)
    grant = commands.add_parser("grant")
    grant.add_argument("id")
    grant.add_argument("capability", choices=("booking-fixture", "memory-fixture", "source-fixture", "profile-fixture"))
    for name in ("revoke", "forget", "show", "admit", "issue", "reconcile"):
        sub = commands.add_parser(name)
        sub.add_argument("id")
    remember = commands.add_parser("remember")
    remember.add_argument("id")
    remember.add_argument("value")
    remember.add_argument("--grant", required=True)
    check = commands.add_parser("check")
    check.add_argument("value")
    prepare = commands.add_parser("prepare")
    for field in ("venue", "date", "time", "timezone"):
        prepare.add_argument("--" + field, required=True)
    prepare.add_argument("--party-size", type=int, required=True)
    prepare.add_argument("--grant", required=True)
    prepare.add_argument("--valid-seconds", type=int, default=900)
    for action in ("profile-author", "profile-list", "profile-forget"):
        sub = commands.add_parser(action, help="explicit synthetic personal context; no model or account connection")
        sub.add_argument("--host", required=True)
        sub.add_argument("--account", required=True)
        if action == "profile-list":
            sub.add_argument("--as-of", required=True)
        elif action == "profile-forget":
            sub.add_argument("--id", required=True)
        else:
            sub.add_argument("--grant", required=True)
            sub.add_argument("--kind", choices=("preference", "goal"), required=True)
            sub.add_argument("--subject", required=True)
            sub.add_argument("--text", required=True)
            sub.add_argument("--from-date")
            sub.add_argument("--until-date")
            sub.add_argument("--supersedes")
    commands.add_parser("load-day-fixture", help="load only the bundled synthetic day with grant day")
    day = commands.add_parser("plan-day", help="propose a synthetic day; no calendar or live actions")
    day.add_argument("id", nargs="?", default="fixture:day")
    commands.add_parser("load-syllabus", help="load only the bundled synthetic fixture with grant syllabus")
    plan = commands.add_parser("plan")
    plan.add_argument("id", nargs="?", default="fixture:syllabus")
    imported = commands.add_parser("import-fixture", help="one explicitly selected synthetic UTF-8 file; no index")
    imported.add_argument("--directory", type=Path, required=True)
    imported.add_argument("--name", required=True)
    imported.add_argument("--source", required=True)
    imported.add_argument("--revision", required=True)
    imported.add_argument("--grant", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            output = check_scalar(args.value)
        else:
            broker = Broker(args.state)
            if args.command.startswith('review-'):
                reviewed = ReviewedObligations(broker)
                if args.command == 'review-admit':
                    output = reviewed.admit(args.id, review_json(args.citation), args.quote, review_json(args.human))
                elif args.command == 'review-inspect':
                    output = reviewed.inspect(args.limit)
                elif args.command == 'review-read':
                    output = reviewed.read(args.id)
                elif args.command == 'review-propose':
                    output = reviewed.propose(args.id, args.now, args.until)
                else:
                    output = reviewed.forget(args.id)
            elif args.command.startswith("profile-"):
                context = PersonalContext(broker)
                if args.command == "profile-author":
                    output = context.author(args.host, args.account, args.grant, args.kind, args.subject,
                                            args.text, args.from_date, args.until_date, args.supersedes)
                elif args.command == "profile-list":
                    output = context.applicable(args.host, args.account, args.as_of)
                else:
                    output = context.forget(args.host, args.account, args.id)
            elif args.command == "demo":
                output = demo(broker)
            elif args.command == "status":
                output = broker.status()
            elif args.command == "inspect":
                output = broker.inspect_state(args.limit)
            elif args.command == "grant":
                output = broker.grant(args.id, args.capability)
            elif args.command == "revoke":
                output = broker.revoke(args.id)
            elif args.command == "remember":
                broker.remember(args.id, args.value, args.grant)
                output = {"id": args.id, "state": "stored", "adapter": "synthetic-memory"}
            elif args.command == "recall":
                output = broker.recall()
            elif args.command == "forget":
                output = broker.forget(args.id)
            elif args.command == "load-syllabus":
                broker.register_source("fixture:syllabus", FIXTURE.read_bytes(), "v1", "syllabus")
                output = {"source": "fixture:syllabus", "revision": "v1", "adapter": "synthetic"}
            elif args.command == "load-day-fixture":
                broker.register_source("fixture:day", DAY_FIXTURE.read_bytes(), "synthetic-v1", "day")
                output = {"source": "fixture:day", "revision": "synthetic-v1", "adapter": "synthetic"}
            elif args.command == "plan-day":
                output = SourceDayPlanner(broker).propose(args.id)
            elif args.command == "plan":
                output = broker.plan(args.id)
            elif args.command == "import-fixture":
                output = broker.import_fixture(args.directory, args.name, args.source, args.revision, args.grant)
            elif args.command == "prepare":
                intent = {field: getattr(args, field) for field in ("venue", "date", "time", "timezone", "party_size")}
                output = broker.prepare(intent, args.grant, time.time() + args.valid_seconds)
            else:
                output = getattr(broker, args.command)(args.id)
        print(json.dumps(output, indent=2, ensure_ascii=False))
        return 0
    except (Rejected, Busy, ValueError) as error:
        print(json.dumps({"status": "rejected", "reason": str(error), "adapter": "synthetic-only"}))
        return 2


if __name__ == "__main__":
    sys.exit(main())

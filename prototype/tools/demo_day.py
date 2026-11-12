"""Disposable synthetic source-to-plan component demo. No private/live access."""
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from imperium.broker import Broker, Rejected
from imperium.source_day import SourceDayPlanner


def main():
    fixture = Path(__file__).resolve().parents[1] / "fixtures/day.json"
    with tempfile.TemporaryDirectory(prefix="imperium-day-demo-") as folder:
        broker = Broker(folder)
        broker.grant("day", "source-fixture")
        broker.register_source("fixture:day", fixture.read_bytes(), "synthetic-v1", "day")
        planner = SourceDayPlanner(broker)
        result = planner.propose("fixture:day")
        broker.revoke("day")
        try:
            planner.propose("fixture:day")
        except Rejected:
            revoked_rejected = True
        else:
            revoked_rejected = False
        print(json.dumps({"fixture_only": True, "plan": result,
                          "revoked_rejected": revoked_rejected,
                          "effects": broker.effects()}, indent=2))


if __name__ == "__main__":
    main()

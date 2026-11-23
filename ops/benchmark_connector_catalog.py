"""Measure the existing planner's request size with synthetic connector catalogs."""

import json

from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import CAPABILITIES
from imperium.pilot.reasoning import ChatReasoner
from test_pilot_reasoning import Response, Session


def app_catalog(count):
    contracts = {
        "read": CAPABILITIES["gmail.read"],
        "send": CAPABILITIES["gmail.send"],
        "availability": CAPABILITIES["calendar.availability"],
        "create": CAPABILITIES["calendar.create"],
    }
    return {
        f"app{number:03d}.{operation}": contract
        for number in range(1, count + 1)
        for operation, contract in contracts.items()
    }


def measure(inventory, offered, reference):
    session = Session(Response({"reply": "Synthetic catalog probe.", "action": None}))
    reasoner = ChatReasoner("http://127.0.0.1:1/v1/chat/completions", "fixture", session=session)
    row = {
        "inventory_apps": inventory,
        "offered_tools": len(offered),
        "reference_tools": len(reference),
        "request_bytes": None,
        "error": None,
    }
    try:
        reasoner.respond(
            history=[{"role": "user", "content": "Explain what this fixture does."}],
            memories=[],
            capabilities=offered,
            catalog_capabilities=reference,
            now="2026-11-23T15:00:00+00:00",
            timezone="America/Chicago",
        )
    except ProviderError as error:
        row["error"] = error.code
    assert len(session.calls) == (0 if row["error"] else 1)
    if session.calls:
        request = session.calls[0][1]["json"]
        row["request_bytes"] = len(json.dumps(request, allow_nan=False).encode("utf-8"))
        assert len(request["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"]) == (
            1 + len(offered)
        )
    return row


def main():
    inventories = {size: app_catalog(size) for size in (1, 25, 100)}
    one, full = inventories[1], inventories[100]
    rows = [measure(size, catalog, catalog) for size, catalog in inventories.items()]
    rows.extend((measure(100, one, full), measure(100, one, one)))
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()

"""Read-only research tool for the two bundled, version-controlled scenarios."""

from dataclasses import dataclass
import json
from pathlib import Path

from solver import solve


@dataclass(frozen=True)
class SelectedInput:
    """Host-side selection for this turn, supplied independently of model output."""

    route: str
    value: float


CATALOG = {
    "a5": ("a5-fixed-ring.json", "sun_rpm"),
    "beam": ("cantilever.json", "tip_load_n"),
}
OTHER_ROUTES = ("clarify", "unsupported", "everyday", "business", "company")


def resolve(proposal, selected):
    if not isinstance(proposal, dict) or type(proposal.get("route")) is not str:
        return {"route": "clarify"}, None
    route = proposal["route"]
    if route not in CATALOG:
        if route in OTHER_ROUTES and set(proposal) == {"route"}:
            return {"route": route}, None
        return {"route": "clarify"}, None
    filename, field = CATALOG[route]
    if (
        not isinstance(selected, SelectedInput)
        or selected.route != route
        or set(proposal) != {"route", field}
        or type(proposal[field]) not in (int, float)
        or type(selected.value) not in (int, float)
        or selected.value != proposal[field]
    ):
        return {"route": "clarify"}, None
    scenario = json.loads((Path(__file__).with_name("examples") / filename).read_bytes())
    if route == "a5":
        scenario["drive"][field] = selected.value
    else:
        scenario[field] = selected.value
    try:
        receipt = solve(scenario)
    except ValueError:
        return {"route": "clarify"}, None
    return {"route": route, field: selected.value}, receipt

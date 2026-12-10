"""Check that the two high-side sense branches meet load current only at the shunt pads."""
from pathlib import Path

import pcbnew as k

board = k.LoadBoard(str(Path(__file__).with_name("source_end.kicad_pcb").resolve()))
components = {fp.GetReference(): fp for fp in board.GetFootprints()}


def point(x, y):
    return k.VECTOR2I(k.FromMM(x), k.FromMM(y))


for shunt_pin, monitor_pin, bend in [("1", "8", point(8.0375, 8.9)), ("2", "7", point(10.675, 8.2875))]:
    shunt = components["R7"].FindPadByNumber(shunt_pin)
    sense = components["U1"].FindPadByNumber(monitor_pin)
    track_set = [t for t in board.GetTracks() if t.GetNetCode() == shunt.GetNetCode()
                 and t.IsOnLayer(k.F_Cu)]
    ends = (shunt.GetPosition(), bend, sense.GetPosition())
    branches = []
    for a, b in zip(ends, ends[1:]):
        matches = [t for t in track_set if {tuple(t.GetStart()), tuple(t.GetEnd())} == {tuple(a), tuple(b)}]
        if len(matches) != 1:
            raise ValueError("Missing dedicated sense segment for " + shunt.GetNetname())
        branches.extend(matches)
    for t in track_set:
        if t in branches:
            continue
        touching = [i for i, branch in enumerate(branches)
                    if t.GetEffectiveShape(k.F_Cu).Collide(branch.GetEffectiveShape(k.F_Cu))]
        if not touching:
            continue
        # Only the load trace at the shunt landing is permitted to contact the sense copper.
        if touching != [0] or shunt.GetPosition() not in (t.GetStart(), t.GetEnd()):
            raise ValueError("Shared load copper on " + shunt.GetNetname() + " measurement branch")
print("Both sense branches join load copper only at the shunt lands.")

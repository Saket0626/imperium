"""Export the native PCB probe locations, in board coordinates, with KiCad Python."""
import csv
import io
from pathlib import Path
import sys

import pcbnew

board = pcbnew.LoadBoard(str(Path(__file__).with_name("source_end.kicad_pcb").resolve()))
stream = io.StringIO(newline="")
writer = csv.writer(stream, lineterminator="\n")
writer.writerow(["Reference", "Pad", "Net", "X_mm", "Y_mm"])
for component in sorted(board.GetFootprints(), key=lambda item: item.GetReference()):
    for pad in sorted(component.Pads(), key=lambda p: (p.GetNumber(), p.GetPosition().x, p.GetPosition().y)):
        point = pad.GetPosition()
        writer.writerow([component.GetReference(), pad.GetNumber(), pad.GetNetname(),
                         pcbnew.ToMM(point.x), pcbnew.ToMM(point.y)])
sys.stdout.buffer.write(stream.getvalue().encode("utf-8"))

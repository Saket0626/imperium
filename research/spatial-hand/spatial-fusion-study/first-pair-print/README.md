# First thumb and index print

Use this pair when you want repeatable attachment for the two paper tracking markers. Both pieces are passive. The foil pads connect to the Uno independently, so the first data capture can also be done with the markers taped to your hand. The contour was developed on a regular right-hand reference measuring 76.2 mm across the knuckles. The first fit on your hand remains an experiment.

![Passive carriers on a reference hand in extension and pinch](pair-on-hand.png)

## File to send

Send **one [thumb and index plate, 3MF](thumb-index-passive.3mf)**. It contains one named thumb and one named index carrier. If the shop takes individual STLs, supply **one [thumb STL](thumb-passive.stl) and one [index STL](index-passive.stl)** instead. All dimensions are in millimetres. This pair uses two short straps and a liner; the housings have no electronics cavity. Ordering circuit boards or printing the older five-part plate is unnecessary for this test.

| Slicer setting | Value used for verification |
|---|---|
| Material and process | PLA, FDM, 0.4 mm nozzle |
| Scale and orientation | 100%; large flat rectangular paper face on the bed; curved side facing up |
| Layers | 0.16 mm, first layer 0.20 mm |
| Walls and infill | Three perimeters, 20% |
| Supports and brim | Both off |
| Quantity | One plate, two parts total |

The saved plate places the thumb at the left (6.01 mm high) and the index at the right (6.70 mm high), separated by 10.6 mm. Both measure 17.4 × 19.6 mm in plan. If a slicer recenters the objects, keep the flat marker faces against the bed. Use the makerspace machine's own PLA temperature, bed and start/end profiles. Generic PrusaSlicer 2.9.2 produced 41 layers, 2.41 cm³ of filament (about 3 g of PLA) and a 27 min 43 s estimate for the pair. The shop's actual time and consumption may differ.

## Assemble for the desk test

1. **Keep track of the two parts** when lifting them off the plate. Check the slot for strands, especially where the roof bridges over the strap. Try actual 6 mm-wide soft flat elastic, about 1.0 mm thick, through the tunnel by hand. The CAD slot height is 1.53 mm. A full side-to-side sweep of a 5.9 × 1.15 mm gauge clears every triangle in each carrier; material texture and bridge sag can narrow the real opening. A strap should slide through without being forced.
2. **Fit the mounts on the proximal segments** with a soft washable liner about 1 mm thick under each saddle. Thread elastic through each mount, leaving at least 10 mm of overlap for a lap seam. Mark the fit, take the mount off, and sew the overlap on the back/side of the finger outside the slot. Keep the elastic loose enough to remove easily. A starting position on the reference hand is about 15 mm from the thumb base joint and 20 mm from the index base joint, toward their tips. Roll the thumb module to the outside away from the index. Leave both flexion creases and the finger pads clear. [Original placement card](../../spatial-A5/mechanical/hand-first/fit-card-letter.pdf)
3. **Print the [thumb, index and knob target sheet](../paper-trial/thumb-index-knob-letter.pdf)** on matte white paper at Actual Size / 100%. Measure the 50 mm check bar. Cut the thumb (ID 2) and index (ID 11) labels to the entire 16 × 16 mm outer white square. The black code is 12 mm. Affix each to its flat land with thin double-sided tape or removable adhesive and preserve the white border. The larger label (ID 37) goes on the physical knob.
4. **Add the foil separately** on the facing pinch surfaces, insulated on the skin side. Put the leads along the backs of the digits with slack at the joints. Check that foil meets foil naturally during a light pinch and that both paper markers face the camera. If the thumb housing twists or rubs against the index, record it and compare with taped paper alone before redesigning the contour. [Foil wiring](../pad-bench/README.md) · [Knob reference and capture setup](../optical-bench/README.md)

## Verification

The two build items and complete object/vertex/triangle records match objects 1 and 2 in the [archived five-carrier plate](../../spatial-A5/mechanical/hand-first/first-print/01-five-finger-tag-saddles.3mf). Each is one connected, closed, consistently oriented mesh with positive volume, a 318.67 mm² downward bed face and minimum Z = 0. The independent STL vertices were decoded and compared to the same source triangles. All three files produced complete toolpaths without slicer warnings under the generic profile. Assembly comfort, actual strap fit and on-hand tracking remain to be measured. [Checks, dimensions and hashes](checks.json)

To repeat extraction and topology verification from a repository checkout, run `python prepare_pair.py --out <new-directory>` here. Add `--slicer "<path to prusa-slicer-console>"` to rerun the three dry slices. Only the mesh is distributed; generate printer-specific toolpaths in the shop's slicer.

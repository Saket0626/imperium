# First desk trial · paper targets

[Print the one-page PDF](thumb-index-knob-letter.pdf) on US Letter, matte white paper, single-sided, **Actual size / 100%**. A regular black-and-white printer works. Disable automatic scaling. A ruler across the outside ends of the solid scale bar should read 50 mm. If it differs visibly, check the print scale before cutting. The [PNG](sheet-preview.png) is a visual preview; the PDF preserves the physical dimensions.

| Target | Black square | Cut square | Placement |
|---|---:|---:|---|
| Thumb, ID 2 | 12 mm | 16 mm | Back of the proximal thumb segment, flat and visible to the webcam |
| Index, ID 11 | 12 mm | 16 mm | Back of the proximal index segment, preserving the fingertip pad |
| Knob, ID 37 | 30 mm | 40 mm | Flat on a disc rigidly attached to the knob, facing the fixed camera |

Cut along the extensions of the pale corner guides to preserve the white margins. Fix the two small squares on removable paper bands or on the optional printed carriers. Keep tape behind the faces to avoid shiny reflections. The conductive pads go on the contacting faces of the thumb and index. A larger disc can carry the reference where the fingertips will not cover it. [Foil wiring and Uno sketch](../pad-bench/README.md)

## See the camera framing before recording

With the camera stationary and facing the knob head, start the optional preview using the same Python environment as the bench. From the `spatial-fusion-study` directory on the prepared Windows machine:

```powershell
.\.venv-bench\Scripts\python.exe .\paper-trial\check_view.py --camera 0
```

Bring the hand close enough that all three markers are detected. Move the test knob and hand toward the central green circle until Thumb, Index, Knob, Axis and Aim all read **OK**. Aim checks the thumb/index midpoint against the recorder's *default* desk target. The demo maps that target to the center of a normalized 640 × 360 image, with a 38.8 px radius for a two-marker pinch after the uncertainty allowance. This is a framing aid. It gives no reading for electrical pad contact, continuous optical qualification or a custom replay target. Press **Q** or **Esc** to release the camera before starting the actual capture.

The optical recorder requires a short marker edge of at least 18 capture pixels, shortest-to-longest edge ratio of at least 0.70, and 20 pixels between the two finger centers to measure the turn axis. A finger marker only 12 mm wide typically needs a close desk view. Move the camera nearer or square the marker to the lens if an ID drops out. Avoid duplicate copies of the same ID in view.

Start with a still, lightly pinched knob. Compare turning it to sliding your fingers against it while the knob stays stationary. The reference must stay on the knob and must be visible during the deliberately hidden-finger cases. Save misses, as well as successful observations. [Start the paired pad and optical recording](../THUMB_INDEX_BEFORE_ORDER.md) · [Optical recorder details](../optical-bench/README.md)

## File verification

The [build script](make_sheet.py) creates vector markers. [Verification](verify_sheet.py) independently renders the delivered Letter PDF at 100, 150 and 300 dpi with Poppler and runs the unchanged bench detector. It checks each black edge, the continuous quiet margin around each tag, the 50 mm bar and cut-out views at approximately 22 and 30 pixels per finger code, with both centered and off-center framing. It also verifies all labels and page bounds. At 300 dpi the rendered bar spans 50.04 mm; the output printer still needs the ruler check. [Machine-readable result](sheet-check.json)

To rebuild, use Python with PyMuPDF, NumPy, OpenCV with ArUco, and Poppler's `pdftoppm`. Run `python make_sheet.py` followed by `python verify_sheet.py --preview sheet-preview.png` in this directory. Merely printing the PDF requires only a PDF reader.

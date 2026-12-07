"""Build the one-page vector marker sheet. Dependencies: PyMuPDF and OpenCV with aruco."""
from pathlib import Path

import cv2 as cv
import pymupdf as pdf

HERE = Path(__file__).resolve().parent
MM = 72 / 25.4
INK = (0.09, 0.12, 0.14)
GRAY = (0.28, 0.32, 0.33)
LIGHT = (0.68, 0.71, 0.71)
DICT = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)


def pt(x, y):
    return pdf.Point(x * MM, y * MM)


def text(page, x, y, msg, size=10, bold=False, color=INK):
    page.insert_text(pt(x, y), msg, fontsize=size, fontname="hebo" if bold else "helv", color=color)


def line(page, x1, y1, x2, y2, color=GRAY, width=0.55):
    page.draw_line(pt(x1, y1), pt(x2, y2), color=color, width=width)


def cut_marks(page, cx, cy, side):
    # Ruler cuts align to imaginary extensions of these marks, so the blank margin survives.
    for sx in [-1, 1]:
        for sy in [-1, 1]:
            x, y = cx + sx * side / 2, cy + sy * side / 2
            line(page, x + sx * .6, y, x + sx * 2.9, y, LIGHT)
            line(page, x, y + sy * .6, x, y + sy * 2.9, LIGHT)


def marker(page, cx, cy, black_side, outer_side, code):
    pix = cv.aruco.generateImageMarker(DICT, code, 6)
    top_x, top_y = cx - black_side / 2, cy - black_side / 2
    tile = black_side / 6
    shape = page.new_shape()
    for row in range(6):
        for col in range(6):
            if pix[row, col] == 0:
                x, y = top_x + tile * col, top_y + tile * row
                shape.draw_rect(pdf.Rect(pt(x, y), pt(x + tile, y + tile)))
    shape.finish(color=None, fill=(0, 0, 0), even_odd=False)
    shape.commit()
    cut_marks(page, cx, cy, outer_side)


def create(out):
    doc = pdf.open()
    page = doc.new_page(width=612, height=792)
    text(page, 16, 18, "VANCE  /  SPATIAL HAND BENCH", 9, True, GRAY)
    text(page, 16, 33, "Thumb, index and knob targets", 23, True)
    text(page, 16, 43, "Print one copy on matte white US Letter paper, single-sided, at Actual Size (100%).", 10)
    text(page, 16, 50, "Measure the check bar before cutting. The short corner guides show the outer cut lines.", 10)
    line(page, 16, 58, 199, 58, LIGHT)

    text(page, 16, 69, "Scale check", 12, True)
    text(page, 16, 79, "The outer ends of the black bar must be 50 mm apart.", 9.5)
    page.draw_rect(pdf.Rect(pt(146, 69), pt(196, 71)), color=None, fill=(0, 0, 0))
    text(page, 162, 79, "50 mm", 9)
    line(page, 16, 86, 199, 86, LIGHT)

    text(page, 16, 98, "Thumb", 14, True)
    text(page, 78, 98, "Index", 14, True)
    text(page, 140, 98, "Knob / dial", 14, True)
    text(page, 16, 105, "ID 2", 9, False, GRAY)
    text(page, 78, 105, "ID 11", 9, False, GRAY)
    text(page, 140, 105, "ID 37", 9, False, GRAY)
    marker(page, 38, 135, 12, 16, 2)
    marker(page, 100, 135, 12, 16, 11)
    marker(page, 165, 135, 30, 40, 37)
    for x in [16, 78]:
        text(page, x, 166, "Cut 16 x 16 mm", 10, True)
        text(page, x, 173, "Black code 12 x 12 mm", 9, False, GRAY)
    text(page, 140, 166, "Cut 40 x 40 mm", 10, True)
    text(page, 140, 173, "Black code 30 x 30 mm", 9, False, GRAY)
    line(page, 16, 182, 199, 182, LIGHT)

    text(page, 16, 196, "Set up the measurement", 14, True)
    text(page, 16, 209, "1.  Keep the white margins. Fix each finger square flat on the back of its finger near", 10)
    text(page, 21, 216, "the knuckle. Leave the fingertip pads free for foil. Keep tape behind the printed face.", 10)
    text(page, 16, 229, "2.  Mount the knob square flat on a rotating disc, facing the fixed camera. Keep it visible", 10)
    text(page, 21, 236, "when the fingers pinch. Start with all three markers visible and the disc stationary.", 10)
    text(page, 16, 249, "3.  Make a slow turn, a quick stop, and a stationary-knob finger slide. The separate", 10)
    text(page, 21, 256, "knob marker lets the recorder compare the knob's motion with your fingers.", 10)
    doc.set_metadata({"title": "VANCE thumb, index and knob targets", "author": "VANCE hand bench"})
    doc.save(str(out), deflate=True, garbage=4, no_new_id=True)
    doc.close()


if __name__ == "__main__":
    create(HERE / "thumb-index-knob-letter.pdf")

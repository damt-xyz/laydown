"""
The built-in sample: an eight-page A5 booklet with trim and bleed, made on demand.

Drawn rather than bundled, so it cannot go stale or missing, and drawn properly: a trim
box, 3 mm of bleed, artwork running off every edge. There are no words in it, because the
app speaks many languages. Pictures run across each pair of facing pages instead, which
shows what a booklet does better than a sentence: on the sheet the halves lie next to the
wrong neighbours, and folding brings them together.
"""

import os
from typing import Callable, Tuple

import fitz

from laydown.engine.utils import mm_to_pt

PAGES = 8
TRIM_W, TRIM_H, BLEED = 148.0, 210.0, 3.0

Colour = Tuple[float, float, float]


def _rgb(code: str) -> Colour:
    return tuple(int(code[i:i + 2], 16) / 255 for i in (1, 3, 5))


_NIGHT = _rgb("#17324A")
_SEA = _rgb("#2F6F8F")
_FOAM = _rgb("#A9CFD3")
_CREAM = _rgb("#F6EDDD")
_SAND = _rgb("#EBCF9E")
_ORANGE = _rgb("#D9822B")
_RUST = _rgb("#B4502A")
_LEAF = _rgb("#5E8C6A")


class _Half:
    """
    One page of a picture that is two pages wide, in millimetres from the spread's own
    top left corner. What falls outside the page is cut off by the page.
    """

    def __init__(self, page: fitz.Page, right: bool):
        self.page = page
        self.shift = TRIM_W if right else 0.0

    def _at(self, x: float, y: float) -> fitz.Point:
        return fitz.Point(mm_to_pt(x - self.shift + BLEED), mm_to_pt(y + BLEED))

    def ground(self, colour: Colour) -> None:
        self.page.draw_rect(self.page.rect, color=None, fill=colour)

    def circle(self, x: float, y: float, radius: float, colour: Colour) -> None:
        self.page.draw_circle(self._at(x, y), mm_to_pt(radius), color=None, fill=colour)

    def shape(self, points, colour: Colour) -> None:
        shape = self.page.new_shape()
        shape.draw_polyline([self._at(x, y) for x, y in points])
        shape.finish(color=None, fill=colour, closePath=True)
        shape.commit()

    def hill(self, left: float, top: float, width: float, colour: Colour) -> None:
        """A smooth rise from the bottom edge and back down to it."""
        floor = TRIM_H + BLEED + 1
        shape = self.page.new_shape()
        middle, reach = left + width / 2, width * 0.24
        shape.draw_bezier(self._at(left, floor), self._at(left + reach, floor),
                          self._at(middle - reach, top), self._at(middle, top))
        shape.draw_bezier(self._at(middle, top), self._at(middle + reach, top),
                          self._at(left + width - reach, floor), self._at(left + width, floor))
        shape.finish(color=None, fill=colour, closePath=True)
        shape.commit()


# Each of these paints 296 x 210 mm: a left and a right page as a reader sees them.

def _cover(half: _Half) -> None:
    """Outside: a low sun behind the hills, half on the back cover, half on the front."""
    half.ground(_NIGHT)
    for radius, colour in ((118, _SEA), (92, _FOAM), (68, _SAND), (46, _ORANGE)):
        half.circle(188, 118, radius, colour)
    half.hill(-70, 118, 250, _RUST)
    half.hill(120, 138, 260, _LEAF)
    half.hill(-10, 164, 330, _NIGHT)


def _arches(half: _Half) -> None:
    half.ground(_CREAM)
    for radius, colour in ((112, _FOAM), (91, _SEA), (70, _NIGHT), (49, _ORANGE), (28, _CREAM)):
        half.circle(148, 213, radius, colour)
    half.circle(52, 48, 17, _RUST)
    half.circle(244, 48, 17, _LEAF)


def _middle(half: _Half) -> None:
    half.ground(_ORANGE)
    for radius, colour in ((88, _SAND), (68, _ORANGE), (48, _CREAM), (28, _RUST), (10, _CREAM)):
        half.circle(148, 105, radius, colour)
    for x, y in ((0, 0), (296, 0), (0, 210), (296, 210)):
        half.circle(x, y, 44, _RUST)


def _sails(half: _Half) -> None:
    half.ground(_FOAM)
    half.circle(66, 56, 24, _CREAM)
    half.shape(((152, 24), (152, 150), (246, 150)), _RUST)
    half.shape(((144, 46), (144, 150), (76, 150)), _ORANGE)
    half.shape(((60, 158), (262, 158), (236, 186), (90, 186)), _NIGHT)
    half.hill(-90, 170, 260, _SEA)
    half.hill(60, 176, 220, _SEA)
    half.hill(170, 168, 260, _SEA)


#: page number -> (picture, is it the right-hand half)
_ART: Tuple[Tuple[Callable[[_Half], None], bool, Colour], ...] = (
    (_cover, True, _CREAM), (_arches, False, _NIGHT), (_arches, True, _NIGHT),
    (_middle, False, _CREAM), (_middle, True, _CREAM), (_sails, False, _CREAM),
    (_sails, True, _CREAM), (_cover, False, _CREAM),
)


def write_sample(path: str) -> str:
    """Write the sample booklet to *path* and return it."""
    doc = fitz.open()
    bold = fitz.Font("hebo")
    for number, (paint, right, ink) in enumerate(_ART, start=1):
        page = doc.new_page(width=mm_to_pt(TRIM_W + 2 * BLEED),
                            height=mm_to_pt(TRIM_H + 2 * BLEED))
        paint(_Half(page, right))
        # Embedded, not the reader's own Helvetica: a sample that failed the preflight it
        # is there to show off would be a poor start.
        page.insert_font(fontname="Bold", fontbuffer=bold.buffer)
        size = 40
        width = bold.text_length(str(number), size)
        x = mm_to_pt(TRIM_W - 12 + BLEED) - width if right else mm_to_pt(12 + BLEED)
        page.insert_text((x, mm_to_pt(TRIM_H - 12 + BLEED)), str(number), fontname="Bold",
                         fontsize=size, color=ink)
        whole = page.rect
        page.set_trimbox(fitz.Rect(*(mm_to_pt(v) for v in (
            BLEED, BLEED, BLEED + TRIM_W, BLEED + TRIM_H))) & whole)
        page.set_bleedbox(whole)
    doc.set_metadata({"title": "Laydown sample booklet", "creator": "Laydown"})
    doc.save(path, garbage=3, deflate=True)
    doc.close()
    return path


def sample_in(folder: str) -> str:
    """The sample's path in *folder*, written there if it isn't already."""
    # A new name with every new drawing, or people would keep the first one they were given.
    path = os.path.join(folder, "Laydown sample.pdf")
    if not os.path.isfile(path):
        os.makedirs(folder, exist_ok=True)
        write_sample(path)
    return path

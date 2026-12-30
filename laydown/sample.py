"""
The built-in sample: an eight-page A5 booklet with trim and bleed, made on demand.

Drawn rather than bundled, so it cannot go stale or missing, and drawn properly — a trim
box, 3 mm of bleed, artwork running off the edge — so everything Laydown does with a
press-ready file can be seen on it.
"""

import os

import fitz

from laydown.engine.utils import mm_to_pt

_INK = (0.10, 0.12, 0.16)
_PAPER = (0.97, 0.95, 0.91)
_ORANGE = (0.82, 0.48, 0.14)
_BLUE = (0.16, 0.30, 0.42)
_SAND = (0.90, 0.80, 0.64)

_TRIM_W, _TRIM_H, _BLEED = 148.0, 210.0, 3.0

_PAGES = (
    ("", ""),
    ("Two pages, one side", "Pages 2 and 7 share a side of a sheet. That is why the preview "
     "shows them next to each other: fold the stack and they end up where they belong."),
    ("Cut lines", "The thin pink lines in the preview show where each page gets cut. They are "
     "never printed. The colour here runs 3 mm past the line, so a cut that is slightly off "
     "still lands on colour. That is bleed."),
    ("The middle", "Pages 4 and 5 sit side by side on one sheet. In a stapled booklet this is "
     "the only pair printed next to each other as you read them."),
    ("The fold", "The staples go through here. Thick booklets push their inner pages out at "
     "the open edge; Creep, in the Layout tab, makes up for it."),
    ("Marks", "Add crop marks in the Marks tab and small ticks appear outside every corner. "
     "Whoever cuts the job lines the knife up on them."),
    ("Other layouts", "Try N-Up for handouts, Step & Repeat for cards and labels, Cut & Stack "
     "for tickets. The preview follows every change."),
    ("", ""),
)


def _rect(x0, y0, x1, y1) -> fitz.Rect:
    """A rectangle in millimetres from the trimmed corner."""
    return fitz.Rect(*(mm_to_pt(v + _BLEED) for v in (x0, y0, x1, y1)))


def write_sample(path: str) -> str:
    """Write the sample booklet to *path* and return it."""
    doc = fitz.open()
    for number, (title, text) in enumerate(_PAGES, start=1):
        page = doc.new_page(width=mm_to_pt(_TRIM_W + 2 * _BLEED),
                            height=mm_to_pt(_TRIM_H + 2 * _BLEED))
        full = page.rect
        # Embedded, not the reader's own Helvetica: a sample that failed the preflight it
        # is there to show off would be a poor start.
        page.insert_font(fontname="Text", fontbuffer=fitz.Font("helv").buffer)
        page.insert_font(fontname="Bold", fontbuffer=fitz.Font("hebo").buffer)
        if number in (1, 8):
            _cover(page, full, front=number == 1)
        else:
            _inside(page, full, number, title, text)
        trim = _rect(0, 0, _TRIM_W, _TRIM_H) & full
        page.set_trimbox(trim)
        page.set_bleedbox(full)
    doc.set_metadata({"title": "Laydown sample booklet", "creator": "Laydown"})
    doc.save(path, garbage=3, deflate=True)
    doc.close()
    return path


def _cover(page: fitz.Page, full: fitz.Rect, front: bool) -> None:
    page.draw_rect(full, color=None, fill=_BLUE)
    # A fan of folded sheets rising from the bottom edge and off both sides.
    for i in range(9):
        x = -20 + i * 22
        page.draw_quad(
            fitz.Quad(_rect(x, 118 + abs(4 - i) * 7, 0, 0).tl, _rect(x + 16, 110 + abs(4 - i) * 7, 0, 0).tl,
                      _rect(x, 216, 0, 0).tl, _rect(x + 16, 216, 0, 0).tl),
            color=None, fill=_ORANGE if i % 2 else _SAND)
    if front:
        page.insert_text(_rect(14, 40, 0, 0).tl, "How sheets", fontname="Bold", fontsize=33,
                         color=_PAPER)
        page.insert_text(_rect(14, 53, 0, 0).tl, "become a book", fontname="Bold", fontsize=33,
                         color=_PAPER)
        page.insert_text(_rect(14, 66, 0, 0).tl, "A sample for trying Laydown", fontname="Text", fontsize=12,
                         color=_SAND)
    else:
        page.insert_textbox(
            _rect(14, 30, 120, 80),
            "Page 8 is the back cover. On the sheet it prints to the left of page 1, "
            "because folding brings it round to the back.",
            fontname="Text", fontsize=13, color=_PAPER, lineheight=1.45)


def _inside(page: fitz.Page, full: fitz.Rect, number: int, title: str, text: str) -> None:
    page.draw_rect(full, color=None, fill=_PAPER)
    colour = (_ORANGE, _BLUE)[number % 2]
    outer_left = number % 2 == 0   # even pages are left-hand pages
    x0, x1 = (-_BLEED, 9) if outer_left else (_TRIM_W - 9, _TRIM_W + _BLEED)
    page.draw_rect(_rect(x0, -_BLEED, x1, _TRIM_H + _BLEED), color=None, fill=colour)
    page.insert_text(_rect(22, 62, 0, 0).tl, title, fontname="Bold", fontsize=23, color=_INK)
    page.insert_textbox(_rect(22, 72, 126, 150), text, fontname="Text", fontsize=12.5,
                        color=_INK, lineheight=1.5)
    label = str(number)
    width = fitz.get_text_length(label, "hebo", 64)
    x = mm_to_pt(22 + _BLEED) if outer_left else mm_to_pt(126 + _BLEED) - width
    page.insert_text((x, mm_to_pt(188 + _BLEED)), label, fontname="Bold", fontsize=64,
                     color=colour)


def sample_in(folder: str) -> str:
    """The sample's path in *folder*, written there if it isn't already."""
    path = os.path.join(folder, "Laydown sample booklet.pdf")
    if not os.path.isfile(path):
        os.makedirs(folder, exist_ok=True)
        write_sample(path)
    return path

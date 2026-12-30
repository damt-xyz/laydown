"""
One coordinate system for every page.

A PDF page can be rotated by a flag, cropped, and have its corner anywhere. PyMuPDF
reports the boxes of such a page in one space (unrotated, measured from the media box)
and the page itself in another (rotated, measured from the crop box). Comparing the two
is how artwork goes missing: up to 0.4.7, a page cropped in Acrobat was imposed with most
of it cut away, and nothing said so.

:func:`normalise_pages` ends the difference before anything reads a box. Afterwards every
page is upright, starts at 0,0 and shows everything there is, so ``page.rect``, the boxes
and ``show_pdf_page`` all speak of the same place.
"""

from dataclasses import dataclass
from typing import ClassVar

import fitz


@dataclass(frozen=True)
class PageFacts:
    """
    The boxes of one normalised page, all in ``page.rect``'s space.

    Reading boxes out of a large document costs more than all the arithmetic done with
    them, and settings change far more often than pages do.
    """
    rect: fitz.Rect        # everything there is: the media box
    cropbox: fitz.Rect     # what a reader shows
    trimbox: fitz.Rect     # the finished page
    bleedbox: fitz.Rect
    normalised: ClassVar[bool] = True

    @property
    def mediabox(self) -> fitz.Rect:
        return self.rect

    @classmethod
    def of(cls, page: fitz.Page) -> "PageFacts":
        """Of a page :func:`normalise_pages` has been over."""
        return cls(fitz.Rect(page.rect), page.artbox, page.trimbox, page.bleedbox)


def set_box(page: fitz.Page, name: str, box: fitz.Rect) -> None:
    """
    Set a page box, clipped to the page.

    Real files carry boxes that stick out of the page, by a rounding error or by miles.
    PyMuPDF refuses to write those, and one such page used to fail the whole job.
    """
    box = fitz.Rect(box) & page.mediabox
    if box.is_empty:
        return  # nowhere near the page: the default is the better guess
    try:
        getattr(page, f"set_{name}")(box)
    except ValueError:
        pass  # still off by a rounding error; the page keeps its default box


def _same(a: fitz.Rect, b: fitz.Rect) -> bool:
    return all(abs(x - y) < 0.01 for x, y in zip(a, b))


def normalise_pages(doc: fitz.Document, crop_in_artbox: bool = False) -> None:
    """
    Make every page upright, uncropped and based at 0,0. In memory only.

    What the page looks like does not change, and neither does the area that would have
    been imposed: a missing trim box means the visible page, so for a cropped page the
    crop is written down as its trim. The crop itself moves to the ArtBox, the one box
    nobody imposes, because it is the only one that survives pages being copied from
    document to document. *crop_in_artbox* says that has already happened to these pages.

    Annotations are not moved: they have been flattened or dropped by now.
    """
    for page in doc:
        media, rotation = page.mediabox, page.rotation
        width, height = media.width, media.height
        # PyMuPDF's box getters measure y from the top of the media box, x as in the file.
        whole = fitz.Rect(media.x0, 0, media.x1, height)
        crop = page.cropbox & whole
        if crop.is_empty:
            crop = whole
        shown = page.artbox & crop if crop_in_artbox else crop
        if shown.is_empty:
            shown = crop

        plain = (rotation == 0 and _same(crop, whole)
                 and abs(media.x0) < 1e-3 and abs(media.y0) < 1e-3)
        if plain:
            if not _same(page.artbox, shown):
                set_box(page, "artbox", shown)
            continue

        # Both default to the crop box, which is what the page shows. A trim box is only
        # good for the part of it that can be seen.
        trim, bleed = page.trimbox & crop, page.bleedbox & whole
        boxes = {"trimbox": crop if trim.is_empty else trim,
                 "bleedbox": crop if bleed.is_empty else bleed, "artbox": shown}

        # *turn* is for boxes, measured from the top; *bake* for the page's content, which
        # is drawn from the bottom. /Rotate turns clockwise.
        turn, bake = {
            0: (fitz.Matrix(1, 0, 0, 1, 0, 0), fitz.Matrix(1, 0, 0, 1, 0, 0)),
            90: (fitz.Matrix(0, 1, -1, 0, height, 0), fitz.Matrix(0, -1, 1, 0, 0, width)),
            180: (fitz.Matrix(-1, 0, 0, -1, width, height),
                  fitz.Matrix(-1, 0, 0, -1, width, height)),
            270: (fitz.Matrix(0, -1, 1, 0, 0, width), fitz.Matrix(0, 1, -1, 0, height, 0)),
        }[rotation]
        bake = fitz.Matrix(1, 0, 0, 1, -media.x0, -media.y0) * bake

        page.wrap_contents()  # so an unbalanced page cannot undo the matrix halfway
        _surround(page, "q " + " ".join(f"{v:.6f}" for v in bake) + " cm\n", "\nQ")
        page.set_rotation(0)
        upright = fitz.Rect(0, 0, width, height)
        if rotation in (90, 270):
            upright = fitz.Rect(0, 0, height, width)
        page.set_mediabox(upright)  # drops the page's other boxes
        # Explicitly, since a crop box can also be inherited from further up the file.
        doc.xref_set_key(page.xref, "CropBox", f"[0 0 {upright.x1:g} {upright.y1:g}]")
        for name, box in boxes.items():
            box = (fitz.Rect(box) + (-media.x0, 0, -media.x0, 0)) * turn
            if not _same(box, upright):
                set_box(page, name, box)


def _surround(page: fitz.Page, before: str, after: str) -> None:
    """Put raw operators before and after everything on the page."""
    doc = page.parent
    streams = []
    for text in (before, after):
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, text.encode())
        streams.append(xref)
    order = [streams[0], *page.get_contents(), streams[1]]
    doc.xref_set_key(page.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in order) + "]")

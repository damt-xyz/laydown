"""
Looking inside the artwork: image resolution, colour space and embedded fonts.

These are the faults that survive every layout check and show up on paper — a logo
pulled off a website, a font the RIP will quietly replace. Finding them means running
each page through MuPDF, which costs about as much as drawing it, so pages are inspected
one at a time and only once per document; the preview does it while it is idle.
"""

from dataclasses import dataclass
from typing import FrozenSet, List, Optional

import fitz

#: Below this, a photo looks visibly soft in print. 300 is the target; 150 is where
#: customers complain.
MIN_IMAGE_DPI = 150.0

#: Images smaller than this on paper (points) are bullets and rules, not photographs.
_IGNORE_BELOW_PT = 18.0

#: The fourteen fonts every PDF reader must supply. Unembedded, they still get replaced
#: by a lookalike on press, so they are reported like any other.
_NOT_EMBEDDED = "n/a"


@dataclass(frozen=True)
class PageInk:
    """What one page's artwork is made of."""
    lowest_dpi: Optional[float] = None   # of its images, at 100% size
    rgb_images: int = 0
    missing_fonts: FrozenSet[str] = frozenset()


def inspect_page(doc: fitz.Document, index: int) -> PageInk:
    """Inspect one page. Never raises: a page MuPDF can't read has nothing to report."""
    try:
        lowest, rgb = None, 0
        page = doc[index]
        for image in page.get_image_info():
            x0, y0, x1, y1 = image["bbox"]
            a, b, c, d = image["transform"][:4]
            # The lengths of the image's own axes, so a rotated picture measures right.
            across, down = (a * a + b * b) ** 0.5, (c * c + d * d) ** 0.5
            if min(x1 - x0, y1 - y0) < _IGNORE_BELOW_PT or not across or not down:
                continue
            # One-bit artwork (scanned line art, masks) is judged by other standards.
            if image.get("bpc", 8) > 1:
                dpi = min(image["width"] / across, image["height"] / down) * 72.0
                lowest = dpi if lowest is None else min(lowest, dpi)
            if image.get("colorspace") == 3:
                rgb += 1
        missing = frozenset(
            font[3].split("+")[-1] for font in doc.get_page_fonts(index)
            if font[1] == _NOT_EMBEDDED and font[2] != "Type3")
        return PageInk(lowest, rgb, missing)
    except Exception:
        return PageInk()


def inspect_document(doc: fitz.Document) -> List[PageInk]:
    """Every page at once, for callers with nothing better to do meanwhile (the CLI)."""
    return [inspect_page(doc, i) for i in range(len(doc))]

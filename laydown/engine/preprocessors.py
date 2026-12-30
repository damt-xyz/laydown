"""
Preprocessor pipeline — transforms applied to source pages before imposition.

The pipeline is: source PDF → preprocess chain → impose engine.

Ownership: a step either mutates the document in place or returns a replacement.
``apply_preprocessors`` closes any intermediate *it* created, and returns the final
document. The caller still owns the document it passed in: if the returned document
is a different object, close both.
"""

import re
from typing import List, Tuple

import fitz

from laydown.engine.data_model import (
    PreprocessorStep,
    PreprocessorType,
    RotateAngle,
    SourceBox,
    SplitDirection,
)
from laydown.engine.utils import mm_to_pt


def flatten_annotations_and_forms(doc: fitz.Document) -> None:
    """
    Remove annotations that are screen-only or hidden, then bake the rest plus
    form-field values into the page content stream, in place.

    Documents without annotations or widgets are untouched so byte-identical
    output is preserved for plain documents.
    """
    has_any = any(page.first_annot or page.first_widget for page in doc)
    if not has_any:
        return

    for page in doc:
        to_delete = []
        for annot in page.annots():
            is_print = bool(annot.flags & fitz.PDF_ANNOT_IS_PRINT)
            is_hidden = bool(annot.flags & fitz.PDF_ANNOT_IS_HIDDEN)
            if not is_print or is_hidden:
                to_delete.append(annot)
        for annot in to_delete:
            page.delete_annot(annot)

        for widget in page.widgets():
            widget.update()

    doc.bake(annots=True, widgets=True)


def apply_preprocessors(
    doc: fitz.Document,
    steps: List[PreprocessorStep],
    flatten: bool = True,
) -> fitz.Document:
    """
    Apply a chain of preprocessor steps to *doc*. Annotations and form fields are
    flattened first unless the caller has already dealt with them (*flatten*).

    Raises ValueError if a step is configured with something that can't be applied —
    a preprocessor must never quietly do nothing.
    """
    if flatten:
        flatten_annotations_and_forms(doc)

    current = doc
    ours = False  # whether `current` is an intermediate we must close on replacement

    try:
        for step in steps:
            if not step.enabled:
                continue
            replacement = current
            if step.type == PreprocessorType.ROTATE_PAGES:
                _rotate(current, step.rotate_angle)
            elif step.type == PreprocessorType.SCALE_PAGES:
                replacement = _scale(current, step.scale_factor)
            elif step.type == PreprocessorType.REORDER_PAGES:
                _reorder(current, step.page_order)
            elif step.type == PreprocessorType.SPLIT_PAGES:
                replacement = _split(current, step.split_direction)
            elif step.type == PreprocessorType.CLONE_PAGES:
                replacement = _clone(current, step.copies)
            elif step.type == PreprocessorType.RESIZE_PAGES:
                replacement = _resize(current, step.resize_width_mm, step.resize_height_mm)
            elif step.type == PreprocessorType.INSERT_BLANKS:
                _insert_blanks(current, step.blank_after)
            else:
                raise ValueError(f"Preprocessor not implemented: {step.type.value}")
            if replacement is not current:
                if ours:
                    current.close()
                current, ours = replacement, True
    except Exception:
        if ours:
            current.close()
        raise

    return current


def normalise_rotation(doc: fitz.Document) -> None:
    """
    Bake every page's /Rotate into its content stream, in place.

    A rotated page is a trap twice over: PyMuPDF's box getters report UNROTATED
    coordinates while ``page.rect`` is the rotated (visual) page, and
    ``show_pdf_page`` mishandles rotated source pages — together they silently
    crop artwork. After this call every page has rotation 0 and its boxes
    describe the visual page, so boxes and placement can be reasoned about in
    one space.

    ``remove_rotation`` resets the Trim/Bleed/Art boxes to the full page, so each
    box is captured first in visual coordinates (``box * page.rotation_matrix``)
    and set again afterwards. A box that already covered the whole page is left
    alone — that is the default the reset produced.

    In-memory only: the caller's document object changes, the file on disk never
    does (nothing here saves).
    """
    for page in doc:
        if page.rotation == 0:
            continue
        visual_rect = fitz.Rect(page.rect)
        boxes = {}
        for name in ("cropbox", "trimbox", "bleedbox", "artbox"):
            box = getattr(page, name)
            if not box.is_empty:
                boxes[name] = box * page.rotation_matrix
        page.remove_rotation()
        for name, box in boxes.items():
            if box.is_empty or box == visual_rect:
                continue
            getattr(page, f"set_{name}")(box)


def _rotate(doc: fitz.Document, angle: RotateAngle) -> None:
    for page in doc:
        page.set_rotation((page.rotation + angle.value) % 360)


def _scale(doc: fitz.Document, factor: float) -> fitz.Document:
    """
    Photographic scaling: the page *and* its artwork change size together.

    Returns a new document. PDF has no in-place way to transform the content of an
    existing page, so each page is re-placed into a resized page with show_pdf_page —
    which keeps everything vector, exactly like imposition itself. Trim/bleed/art
    boxes travel with the artwork.
    """
    if factor <= 0:
        raise ValueError(f"Scale factor must be greater than 0, got {factor}")
    if factor == 1.0:
        return doc

    # A rotated page's boxes are reported in unrotated coordinates while
    # page.rect is the rotated page, and show_pdf_page mishandles rotated
    # sources — re-placing one would mis-scale its boxes and crop artwork.
    # Normalise first, whether the rotation came from the source file or an
    # earlier Rotate step. In place, which a step is allowed to do.
    normalise_rotation(doc)

    out = fitz.open()
    for page in doc:
        area = page.rect
        new_page = out.new_page(width=area.width * factor, height=area.height * factor)
        new_page.show_pdf_page(new_page.rect, doc, page.number)

        for name in ("trimbox", "bleedbox", "artbox"):
            box = getattr(page, name)
            if box is None or box == area:
                continue
            scaled = fitz.Rect(
                (box.x0 - area.x0) * factor, (box.y0 - area.y0) * factor,
                (box.x1 - area.x0) * factor, (box.y1 - area.y0) * factor,
            ) & new_page.rect
            if not scaled.is_empty:
                getattr(new_page, f"set_{name}")(scaled)

    return out


def _reorder(doc: fitz.Document, order_expr: str) -> None:
    """
    Reorder pages in place. Accepts "reverse" or 1-based page numbers: "4,3,2,1".

    The order must be a permutation of the whole document. Listing a subset used to
    mean "delete the rest", which is not something anyone types a *reorder* to get —
    use the Layout page range to select pages.
    """
    expr = order_expr.strip()
    if not expr:
        return

    n = len(doc)
    if expr.lower() == "reverse":
        doc.select(list(range(n - 1, -1, -1)))
        return

    try:
        new_order = [int(part.strip()) - 1 for part in expr.split(",")]
    except ValueError:
        raise ValueError(
            f"Page order must be 'reverse' or comma-separated page numbers "
            f"(e.g. '4,3,2,1'), got {order_expr!r}"
        ) from None

    outside = sorted({i + 1 for i in new_order if i < 0 or i >= n})
    if outside:
        raise ValueError(
            f"Page order refers to page(s) {', '.join(map(str, outside))}, "
            f"outside this document (1-{n})"
        )
    if sorted(new_order) != list(range(n)):
        raise ValueError(
            f"Page order must list every one of the {n} pages exactly once "
            f"(got {len(new_order)}). To impose only some pages, use the page range."
        )

    doc.select(new_order)


# ── steps that rebuild pages ─────────────────────────


def _bleed_margins(page: fitz.Page) -> Tuple[float, float, float, float]:
    """Artwork past the trim (left, top, right, bottom), as the file declares it."""
    trim, bleed = page.trimbox & page.rect, page.bleedbox & page.rect
    if trim.is_empty or bleed.is_empty:
        return 0.0, 0.0, 0.0, 0.0
    return (max(0.0, trim.x0 - bleed.x0), max(0.0, trim.y0 - bleed.y0),
            max(0.0, bleed.x1 - trim.x1), max(0.0, bleed.y1 - trim.y1))


def _set_boxes(page: fitz.Page, trim: fitz.Rect) -> None:
    """Mark *trim* as the finished page and everything around it as bleed."""
    trim = fitz.Rect(trim) & page.rect
    if not trim.is_empty and trim != page.rect:
        page.set_trimbox(trim)
        page.set_bleedbox(page.rect)


def _split(doc: fitz.Document, direction: SplitDirection) -> fitz.Document:
    """
    Cut every page down the middle of its finished area: two pages out for one in.

    Bleed is kept on all four sides. Along the cut it is the start of the other half,
    which is exactly what a spread that runs through the fold should bleed with.
    """
    normalise_rotation(doc)
    out = fitz.open()
    for page in doc:
        trim = page.trimbox & page.rect
        if trim.is_empty:
            trim = fitz.Rect(page.rect)
        left, top, right, bottom = _bleed_margins(page)
        if direction == SplitDirection.LEFT_RIGHT:
            middle = (trim.x0 + trim.x1) / 2
            halves = (fitz.Rect(trim.x0, trim.y0, middle, trim.y1),
                      fitz.Rect(middle, trim.y0, trim.x1, trim.y1))
        else:
            middle = (trim.y0 + trim.y1) / 2
            halves = (fitz.Rect(trim.x0, trim.y0, trim.x1, middle),
                      fitz.Rect(trim.x0, middle, trim.x1, trim.y1))
        for half in halves:
            area = fitz.Rect(half.x0 - left, half.y0 - top,
                             half.x1 + right, half.y1 + bottom) & page.rect
            new = out.new_page(width=area.width, height=area.height)
            new.show_pdf_page(new.rect, doc, page.number, clip=area)
            _set_boxes(new, half + (-area.x0, -area.y0, -area.x0, -area.y0))
    return out


def _clone(doc: fitz.Document, copies: int) -> fitz.Document:
    """Every page *copies* times in a row: 1,1,2,2 …"""
    if copies < 1:
        raise ValueError(f"Copies must be at least 1, got {copies}")
    if copies == 1:
        return doc
    out = fitz.open()
    for i in range(len(doc)):
        for _ in range(copies):
            out.insert_pdf(doc, from_page=i, to_page=i, final=False)
    return out


def _resize(doc: fitz.Document, width_mm: float, height_mm: float) -> fitz.Document:
    """
    Give every page the same finished size, its artwork scaled to fit and centred.

    The way to impose a file that mixes A4 and Letter. Proportions are kept, so a page
    of another shape gets white bands rather than a stretched picture.
    """
    if width_mm <= 0 or height_mm <= 0:
        raise ValueError(f"Page size must be greater than 0, got {width_mm} x {height_mm} mm")
    normalise_rotation(doc)
    width, height = mm_to_pt(width_mm), mm_to_pt(height_mm)
    out = fitz.open()
    for page in doc:
        trim = page.trimbox & page.rect
        if trim.is_empty:
            trim = fitz.Rect(page.rect)
        scale = min(width / trim.width, height / trim.height)
        left, top, right, bottom = (m * scale for m in _bleed_margins(page))
        new = out.new_page(width=width + left + right, height=height + top + bottom)
        finished = fitz.Rect(left, top, left + width, top + height)
        art = fitz.Rect(trim.x0 - left / scale, trim.y0 - top / scale,
                        trim.x1 + right / scale, trim.y1 + bottom / scale)
        x = left + (width - trim.width * scale) / 2
        y = top + (height - trim.height * scale) / 2
        new.show_pdf_page(
            fitz.Rect(x - left, y - top,
                      x + trim.width * scale + right, y + trim.height * scale + bottom),
            doc, page.number, clip=art)
        _set_boxes(new, finished)
    return out


def _insert_blanks(doc: fitz.Document, where: str) -> None:
    """
    Add empty pages after the given page numbers, in place. 0 means before the first.

    Numbers refer to the document as it was, so "1,8" puts one after each of those pages
    whatever the first insertion did to the numbering. Repeat a number for more blanks.
    """
    expr = re.sub(r"\s+", "", where)
    if not expr:
        return
    n = len(doc)
    try:
        positions = sorted((int(part) for part in expr.split(",") if part), reverse=True)
    except ValueError:
        raise ValueError(
            f"Blank pages need page numbers separated by commas (e.g. '0,1,8'), "
            f"got {where!r}") from None
    for position in positions:
        if not 0 <= position <= n:
            raise ValueError(
                f"Cannot add a blank after page {position}: this document has {n} pages")
    for position in positions:
        like = doc[max(0, position - 1)]
        media, trim, crop = like.mediabox, like.trimbox, like.cropbox
        rotation = like.rotation
        doc.new_page(pno=position if position < n else -1,
                     width=media.width, height=media.height)
        blank = doc[position]
        if trim != crop:
            blank.set_trimbox(trim & blank.rect)
        blank.set_rotation(rotation)


# ── making bleed ─────────────────────────────────────


def append_content(page: fitz.Page, stream: str, under: bool = False) -> None:
    """Add raw drawing operators over (or *under*) a page's content, in PDF y-up space."""
    doc = page.parent
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, stream.encode())
    order = [xref] + page.get_contents() if under else page.get_contents() + [xref]
    doc.xref_set_key(
        page.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in order) + "]")


def make_bleed(doc: fitz.Document, box: SourceBox, bleed_mm: float) -> fitz.Document:
    """
    Give every page at least *bleed_mm* of artwork past its finished edge.

    Pages that already carry it are copied as they are. For the rest, the finished page
    is reflected in each of its edges and corners, so colours, photos and patterns run
    on seamlessly past the cut. It is the same vector artwork drawn again mirrored.
    """
    from laydown.engine.geometry import source_page_box  # geometry needs nothing from here

    bleed = mm_to_pt(bleed_mm)
    lacking = []
    for page in doc:
        finished, have = source_page_box(page, box), page.rect
        lacking.append(min(finished.x0 - have.x0, finished.y0 - have.y0,
                           have.x1 - finished.x1, have.y1 - finished.y1) < bleed - 0.05)
    if not any(lacking):
        return doc

    out = fitz.open()
    for page, short in zip(doc, lacking):
        if not short:
            out.insert_pdf(doc, from_page=page.number, to_page=page.number, final=False)
            continue
        finished = source_page_box(page, box)
        w, h = finished.width, finished.height
        new = out.new_page(width=w + 2 * bleed, height=h + 2 * bleed)
        centre = fitz.Rect(bleed, bleed, bleed + w, bleed + h)
        new.show_pdf_page(centre, doc, page.number, clip=finished)
        # The page's own form, not the one nested inside it.
        name = next(x[1] for x in out.get_page_xobjects(new.number) if x[1].startswith("fzFrm"))
        # Reflecting x about the left edge is x' = 2*bleed - x; about the right edge,
        # x' = 2*(bleed + w) - x. The same for y. The copies go underneath and tuck a
        # hair (0.04 mm) under the original: butted edge to edge, the two soft edges
        # let a thin pale line through right where the cut goes.
        tuck = 0.05
        xs = ((1, 0.0), (-1, 2 * (bleed + tuck)), (-1, 2 * (bleed + w - tuck)))
        ys = ((1, 0.0), (-1, 2 * (bleed + tuck)), (-1, 2 * (bleed + h - tuck)))
        append_content(new, " ".join(
            f"q {sx} 0 0 {sy} {tx:.4f} {ty:.4f} cm /{name} Do Q"
            for sx, tx in xs for sy, ty in ys if (sx, sy) != (1, 1)), under=True)
        new.set_trimbox(centre & new.rect)
        new.set_bleedbox(new.rect)
        if box == SourceBox.CROP:
            new.set_cropbox(centre & new.rect)
    return out

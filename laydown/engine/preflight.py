"""
Preflight — say what's wrong before the press does.

0.2.0 discovered problems at export: "Margins/gutters too large for sheet size"
arrived as an exception after the operator hit Generate, and subtler issues (a source
with no trim box, bleed with nowhere to go, a page count that doesn't fold) arrived
at the guillotine. Imposition Wizard has had a preflight dashboard for years; this is
the same idea sized to Laydown.

Checks are pure functions of a Project plus the source document, so they run on every
settings change without touching the UI.

The source is inspected exactly as the imposition will see it: preprocessors applied
(on a copy — the caller's document is never touched) and the page range selected
before any page is looked at. A caller that already holds the prepared source (the
preview does) passes that instead, and the checks cost next to nothing. And preflight never raises for a document it cannot
read — an unreadable document is an ERROR finding, not a stack trace, because the
operator cannot act on what the strip never shows.
"""

import os
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Sequence, Tuple

import fitz

from laydown.engine.data_model import (
    BookletMode, LayoutType, MarkType, PageScaling, Project, SourceBox,
)
from laydown.engine.geometry import (
    bleed_caps, cell_grid, grid_for, is_auto_grid, source_boxes,
)
from laydown.engine.inspection import MIN_IMAGE_DPI, PageInk
from laydown.engine.source import ExtraContent, PageFacts, Prepared, prepare_document
from laydown.engine.utils import is_network_path, parse_page_range, pt_to_mm


class Severity(Enum):
    ERROR = "Error"      # imposition will fail or the output is unusable
    WARNING = "Warning"  # it will produce output, but probably not what was wanted
    NOTE = "Note"        # worth knowing


@dataclass(frozen=True)
class Finding:
    severity: Severity
    message: str
    detail: str = ""

    def __str__(self) -> str:
        return f"{self.severity.value}: {self.message}"


def preflight(
    project: Project,
    source: Optional[fitz.Document] = None,
    prepared: Optional[Prepared] = None,
    inspected: Optional[Sequence[PageInk]] = None,
) -> List[Finding]:
    """
    Everything worth telling the operator about this job, worst first.

    *source* is optional so the sheet-geometry checks work with no PDF loaded.
    *inspected* is what :mod:`laydown.engine.inspection` found, one entry per page of
    the prepared document; without it the artwork itself is not judged.
    """
    findings: List[Finding] = []
    findings += _check_sheet(project)
    findings += _check_marks(project)
    if prepared is not None:
        findings += _guarded(lambda: _inspect_prepared(project, prepared, inspected))
    elif source is not None:
        findings += _guarded(lambda: _inspect_document(project, source, inspected))
    else:
        findings += _check_gutters(project)
    findings.sort(key=lambda f: list(Severity).index(f.severity))
    return findings


def _check_sheet(project: Project) -> List[Finding]:
    try:
        cols, rows = (1, 1) if is_auto_grid(project.layout) else grid_for(project.layout)
    except ValueError as exc:
        return [Finding(Severity.ERROR, str(exc))]

    if project.layout.layout_type == LayoutType.BOOKLET:
        cols, rows = 2, 1
    try:
        cell_grid(project, cols, rows)
    except ValueError as exc:
        return [Finding(
            Severity.ERROR, str(exc),
            "Reduce the margins or gutters, or use a larger sheet.",
        )]
    return []


# ── marks ───────────────────────────────────────────


def _check_marks(project: Project) -> List[Finding]:
    """
    A custom mark whose artwork is missing is skipped silently at export time —
    marks.py must never take a job down over a mark — so this is where it is said.
    """
    findings: List[Finding] = []
    for mark in project.marks:
        if mark.mark_type != MarkType.CUSTOM_MARK or not mark.enabled:
            continue
        path = mark.mark_pdf_path.strip()
        if not path:
            continue  # nothing configured; export skips it quietly too
        if is_network_path(path):
            # Checked before any filesystem call: even looking at a network path
            # makes Windows sign in to that server with the user's credentials.
            findings.append(Finding(
                Severity.WARNING,
                "Custom mark PDF is on a network location, so it is not used "
                "— copy it to this computer",
                f"The mark points at {path}. Laydown does not open files on other "
                "computers for marks, so it is skipped at export time.",
            ))
            continue
        name = os.path.basename(path)
        if not os.path.isfile(path):
            findings.append(Finding(
                Severity.WARNING,
                f"Custom mark PDF '{name}' does not exist, so the mark will not be drawn",
                f"The mark is configured to use {path}, but there is no file there, "
                "so it is silently skipped at export time.",
            ))
            continue
        try:
            with fitz.open(path) as art:
                if not len(art):
                    raise ValueError("no pages")
        except Exception:
            findings.append(Finding(
                Severity.WARNING,
                f"Custom mark PDF '{name}' cannot be opened, so the mark will not be drawn",
                "A mark PDF that is not readable as a PDF with pages is silently "
                "skipped at export time.",
            ))
    return findings


# ── bleed and its neighbours ───────────────────────


def _check_gutters(project: Project) -> List[Finding]:
    """Bleed against the gutters alone, for when there is no document to measure."""
    bleed = project.source.bleed_mm
    if bleed <= 0 or project.layout.layout_type == LayoutType.BOOKLET:
        return []  # a booklet's bleed stops at the fold by itself
    if is_auto_grid(project.layout):
        cols, rows = 2, 2  # unknown without a page; assume it has neighbours
    else:
        try:
            cols, rows = grid_for(project.layout)
        except ValueError:
            return []  # the sheet check has already reported the broken layout

    tight = []
    if cols > 1 and 2 * bleed > project.layout.gutter_h_mm + 0.01:
        tight.append(project.layout.gutter_h_mm / 2)
    if rows > 1 and 2 * bleed > project.layout.gutter_v_mm + 0.01:
        tight.append(project.layout.gutter_v_mm / 2)
    return [_tight_gutter(bleed, min(tight))] if tight else []


def _tight_gutter(bleed: float, room: float) -> Finding:
    return Finding(
        Severity.WARNING,
        f"{bleed:g} mm of bleed is wider than half the gutter, so only {room:.2g} mm of "
        "it prints where pages meet",
        "Neighbouring pages share the gutter between them, and one page's bleed must not "
        "print on the next. Widen the gutters to at least twice the bleed, or cut "
        "neighbours apart with a single cut and leave the bleed at 0.",
    )


def _check_bleed_room(project: Project, job) -> List[Finding]:
    """The bleed every page actually gets, measured on the first full sheet."""
    bleed = project.source.bleed_mm
    if bleed <= 0 or not job.plan:
        return []
    if project.layout.layout_type == LayoutType.BOOKLET:
        if project.layout.booklet_mode != BookletMode.PERFECT_BOUND:
            return []  # folded, never cut there: no bleed belongs at the spine
        return [Finding(
            Severity.NOTE,
            "Bleed stops at the fold",
            "The facing page starts right at the fold, so bleed on the spine side is "
            "left out. A gutter gives the binder room to mill the spine.",
        )]
    sheet = job.plan[0]
    room = min(
        (cap for placement, (_, _, _, placed) in zip(sheet.placements, job.place(0))
         for cap in bleed_caps(project, sheet, placement, placed.trim)),
        default=float("inf"))
    if room == float("inf") or pt_to_mm(room) >= bleed - 0.01:
        return []
    return [_tight_gutter(bleed, max(0.0, pt_to_mm(room)))]


# ── the source document ────────────────────────────


def _guarded(check) -> List[Finding]:
    """
    Inspect the source as the imposition will see it — and never raise.

    Anything unexpected while reading the document becomes an ERROR finding rather
    than an exception, so a broken document is reported instead of blanking the
    preflight strip (the UI used to swallow the exception and show nothing at all).
    """
    try:
        return check()
    except Exception as exc:
        return [Finding(
            Severity.ERROR,
            f"Preflight could not inspect this PDF: {str(exc).rstrip('.')}",
            "The document could not be read the way the imposition will read it, so "
            "nothing else about it could be checked.",
        )]


def locked_finding() -> Finding:
    return Finding(
        Severity.ERROR,
        "The source PDF is password-protected and cannot be imposed",
        "Open it in Laydown and type its password, or save a copy without one "
        "(print-to-PDF or qpdf --decrypt) and load that.",
    )


def _inspect_document(
    project: Project, source: fitz.Document, inspected: Optional[Sequence[PageInk]],
) -> List[Finding]:
    if source.is_encrypted:
        return [locked_finding()]
    if len(source) == 0:
        return [Finding(
            Severity.ERROR,
            "The source PDF has no pages",
            "Every layout needs at least one page.",
        )]
    try:
        # A copy, because preparing rewrites pages and closes what it was given.
        prepared = prepare_document(project, fitz.open("pdf", source.tobytes()))
    except ValueError as exc:
        return [step_finding(exc)]
    with prepared:
        return _inspect_prepared(project, prepared, inspected)


def step_finding(exc: Exception) -> Finding:
    return Finding(
        Severity.ERROR,
        f"A preprocessor cannot be applied: {str(exc).rstrip('.')}",
        "Imposition runs the same steps on the same pages, so the export will "
        "fail the same way.",
    )


def _inspect_prepared(
    project: Project, prepared: Prepared, inspected: Optional[Sequence[PageInk]],
) -> List[Finding]:
    from laydown.engine.impose import Job

    expr = project.layout.page_range.strip()
    if expr:
        try:
            parse_page_range(expr, len(prepared))
        except ValueError as exc:
            return [Finding(
                Severity.ERROR,
                f"The page range cannot be used: {str(exc).rstrip('.')}",
                "Imposition reads the same page range, so the export will fail the "
                "same way.",
            )]
    try:
        job = Job(project, prepared)
    except ValueError:
        job = None  # the sheet itself is impossible, which _check_sheet has reported

    indices = parse_page_range(expr, len(prepared)) if expr else range(len(prepared))
    pages = [prepared.facts[i] for i in indices]
    # Steps can move, split and repeat pages; the notes were made on the original, so
    # with any step switched on the whole document's notes are the honest answer.
    has_steps = any(step.enabled for step in project.preprocessors)
    extras = (prepared.extras if has_steps or len(prepared.extras) != len(prepared)
              else [prepared.extras[i] for i in indices])

    findings = _check_pages(project, pages, extras)
    if job is not None:
        findings += _check_bleed_room(project, job)
        scales = _check_fit(project, pages, job, findings)
        if inspected:
            findings += _check_artwork([(i + 1, inspected[i]) for i in indices], scales)
    return findings


def _raw_box(page, which: SourceBox) -> fitz.Rect:
    if which == SourceBox.MEDIA:
        return page.mediabox
    if which == SourceBox.CROP:
        return page.cropbox
    if which == SourceBox.BLEED:
        return page.bleedbox
    return page.trimbox


def _box_as_rendered(page, box: fitz.Rect) -> fitz.Rect:
    """
    A raw PDF box moved into the space the page renders in — page.rect's.

    The box getters report /Rotate-unrotated coordinates while page.rect is the
    turned page, so comparing them directly answers the wrong question on a
    rotated page. page.rect is exactly the cropbox pushed through
    page.rotation_matrix and shifted to the origin, so the same trip puts a raw
    box alongside it.
    """
    m = page.rotation_matrix
    crop = page.cropbox * m
    dx = page.rect.x0 - crop.x0
    dy = page.rect.y0 - crop.y0
    r = box * m
    return fitz.Rect(r.x0 + dx, r.y0 + dy, r.x1 + dx, r.y1 + dy)


def _available_bleed_mm(page, which: SourceBox) -> float:
    """How much artwork exists beyond the imposed box, on its tightest side."""
    r = page.rect
    p = _box_as_rendered(page, _raw_box(page, which))
    return pt_to_mm(min(p.x0 - r.x0, r.x1 - p.x1, p.y0 - r.y0, r.y1 - p.y1))


def _check_pages(
    project: Project,
    pages: List[PageFacts],
    extras: List[ExtraContent],
) -> List[Finding]:
    findings: List[Finding] = []

    if project.source.box == SourceBox.TRIM:
        # TrimBox defaults to the CropBox, so an equal pair means "no trim box" —
        # a comparison inside one unrotated space, so page rotation cannot flip
        # the answer either way.
        lacking = sum(1 for p in pages if p.trimbox == p.cropbox)
        if lacking == len(pages):
            findings.append(Finding(
                Severity.NOTE,
                "This PDF has no trim box, so the whole page is being imposed",
                "That is the right behaviour for an ordinary PDF. If it was exported "
                "for print and should carry a trim box, check the export settings.",
            ))
        elif lacking:
            findings.append(Finding(
                Severity.NOTE,
                f"{lacking} of {len(pages)} pages have no trim box, "
                "so those pages are imposed whole",
                "A page without a trim box falls back to its crop box, which is the "
                "right behaviour for an ordinary PDF.",
            ))

    if project.source.bleed_mm > 0:
        available = min(_available_bleed_mm(p, project.source.box) for p in pages)
        if project.source.bleed_mm > available + 0.01:
            findings.append(Finding(
                Severity.WARNING,
                f"Asked for {project.source.bleed_mm:g} mm of bleed but the tightest "
                f"page only carries {max(available, 0):.1f} mm",
                "The bleed is clamped to the artwork that exists, so the cut edge may "
                "run out of ink. 'Make missing bleed' (Source) mirrors the edge of the "
                "page outwards to fill it.",
            ))

    sizes = {(round(p.rect.width, 1), round(p.rect.height, 1)) for p in pages}
    if len(sizes) > 1:
        findings.append(Finding(
            Severity.WARNING,
            f"The source mixes {len(sizes)} different page sizes",
            "Each page is fitted to its cell individually, so they will not line up.",
        ))

    n_annots = sum(e.annotations for e in extras)
    n_fields = sum(e.fields for e in extras)
    if n_annots or n_fields:
        carried = " and ".join(
            f"{n} {name}{'s' if n != 1 else ''}"
            for n, name in ((n_annots, "annotation"), (n_fields, "form field"))
            if n
        )
        has_printable = any(e.printable for e in extras)
        if has_printable:
            findings.append(Finding(
                Severity.NOTE,
                f"The source carries {carried} that will be flattened into the output (screen-only ones are left out)",
                "Printable annotations and filled form fields are flattened into the page "
                "content; screen-only ones are left out.",
            ))
        else:
            findings.append(Finding(
                Severity.WARNING,
                f"The source carries {carried} that will not appear in the output",
                "Pages are placed with their printed contents only; annotations and form "
                "field values are dropped. Flatten them into the page contents first "
                "(e.g. print-to-PDF) if they must print.",
            ))

    return findings


def _check_fit(
    project: Project, pages: List[PageFacts], job, findings: List[Finding],
) -> List[float]:
    """Report how pages sit in their cells; returns the scale each one prints at."""
    layout = project.layout

    if layout.layout_type == LayoutType.BOOKLET:
        count = len(pages)
        if count % 4:
            findings.append(Finding(
                Severity.NOTE,
                f"{count} pages will be padded to {((count + 3) // 4) * 4} with blanks",
                "A folded sheet always carries four pages. Use 'Blanks in the middle' "
                "to keep a printed back cover.",
            ))
    elif layout.double_sided and len(pages) % 2:
        findings.append(Finding(
            Severity.NOTE,
            f"{len(pages)} pages is an odd number, so the last back is blank",
            "Double-sided pages come in pairs: page 1 with page 2 behind it, and so on.",
        ))

    cells = next((sheet.cells for sheet in job.plan if sheet.placements), None)
    if not cells:
        return [1.0] * len(pages)
    cell = cells[0]
    may_turn = layout.auto_rotate or job.plan[0].turned_pages
    scales = []
    wastes = []
    for page in pages:
        place, _ = source_boxes(page, project.source)
        fit = min(cell.width / place.width, cell.height / place.height)
        if may_turn:
            fit = max(fit, min(cell.width / place.height, cell.height / place.width))
        scale = min(1.0, fit) if layout.scaling == PageScaling.ACTUAL_SIZE else fit
        scales.append(scale)
        wastes.append(
            1.0 - (place.width * scale * place.height * scale) / (cell.width * cell.height)
        )

    biggest, smallest = max(scales), min(scales)

    if layout.scaling == PageScaling.FIT_TO_CELL and biggest > 1.001:
        findings.append(Finding(
            Severity.WARNING,
            f"Pages are being enlarged to {biggest * 100:.0f}% to fill their cell",
            "Imposition scales pages to fill their cell — up as well as down. Smaller "
            "cells (a smaller sheet, tighter margins, or more pages per sheet) would "
            "keep them at or below 100%, which matters if the job has to hold its "
            "dimensions.",
        ))

    if smallest < 0.999:
        # Graded rather than shouted. Fitting A4 two-up onto A3 with any margin at all
        # lands near 97%, and that is the job this tool is *for* — warning about it
        # every time would just teach the operator to ignore the strip. A serious
        # reduction still gets a warning, and dimensional work still gets told.
        severity = Severity.WARNING if smallest < 0.9 else Severity.NOTE
        findings.append(Finding(
            severity,
            f"Pages are being scaled to {smallest * 100:.0f}% to fit their cell",
            "Imposition scales pages to fill their cell — down here, and up when the "
            "artwork is smaller than the cell. A larger sheet, smaller margins, or "
            "fewer pages per sheet would keep them at 100% — which matters if the job "
            "has to hold its dimensions."
            + ("" if layout.auto_rotate else " Turning pages to fit may also help."),
        ))

    worst_waste = max(wastes)
    if 0.35 < worst_waste < 1.0 and smallest >= 0.999:
        findings.append(Finding(
            Severity.NOTE,
            f"About {worst_waste * 100:.0f}% of each cell is empty",
            "The page is smaller than its cell or shaped differently. 'As many as fit' "
            "(Layout) packs pages of this size as tightly as the sheet allows.",
        ))
    return scales


# ── the artwork itself ─────────────────────────────


def _pages_text(numbers: List[int]) -> str:
    """'page 4', 'pages 1, 4 and 9', 'pages 1, 2, 3 and 14 more'."""
    if len(numbers) == 1:
        return f"page {numbers[0]}"
    if len(numbers) <= 4:
        return f"pages {', '.join(map(str, numbers[:-1]))} and {numbers[-1]}"
    return f"pages {', '.join(map(str, numbers[:3]))} and {len(numbers) - 3} more"


def _check_artwork(
    inked: List[Tuple[int, PageInk]], scales: List[float],
) -> List[Finding]:
    """Faults in the pictures and fonts of (page number, ink), at printed size."""
    findings: List[Finding] = []

    soft = [(ink.lowest_dpi / scale, number)
            for (number, ink), scale in zip(inked, scales)
            if ink.lowest_dpi is not None and scale > 0
            and ink.lowest_dpi / scale < MIN_IMAGE_DPI - 0.5]
    if soft:
        findings.append(Finding(
            Severity.WARNING,
            f"Low-resolution images on {_pages_text([n for _, n in soft])}: "
            f"down to {min(dpi for dpi, _ in soft):.0f} dpi",
            f"Images print soft below about {MIN_IMAGE_DPI:.0f} dpi; 300 is the usual "
            "target. Ask for the original pictures, or place them smaller.",
        ))

    fonts = sorted({name for _, ink in inked for name in ink.missing_fonts})
    if fonts:
        where = [n for n, ink in inked if ink.missing_fonts]
        shown = ", ".join(fonts[:3]) + (f" and {len(fonts) - 3} more" if len(fonts) > 3 else "")
        findings.append(Finding(
            Severity.WARNING,
            f"Fonts are not embedded ({shown}) on {_pages_text(where)}",
            "The printer's system will substitute its own version, which can change "
            "letter shapes and line breaks. Export the PDF again with fonts embedded.",
        ))

    rgb = [n for n, ink in inked if ink.rgb_images]
    if rgb:
        findings.append(Finding(
            Severity.NOTE,
            f"RGB images on {_pages_text(rgb)}",
            "They will be converted to CMYK by whoever prints the job, and bright "
            "colours can shift. Laydown passes them through unchanged.",
        ))
    return findings
